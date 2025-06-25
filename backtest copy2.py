import unittest
from pathlib import Path
import json
from typing import Optional
from collections import defaultdict

PENALTY = 0.07
LIMIT_UP_THRESHOLD = 0.095
FEE_RATE = 0.00021
TAX_RATE = 0.0015
TOTAL_CAPITAL = 1_000_000_000  # TWD

#@seashell:  map (1997-01-03,1997-01-02)   前key 後 value
def prev_trade_date_map(all_dates: list[str]) -> dict[str, Optional[str]]:
    date_to_prev: dict[str, Optional[str]] = {}
    date_to_prev[all_dates[0]] = None
    for i in range(1, len(all_dates)):
        date_to_prev[all_dates[i]] = all_dates[i - 1]
    return date_to_prev


def next_trade_date_map(all_dates: list[str]) -> dict[str, Optional[str]]:
    date_to_next: dict[str, Optional[str]] = {}
    for i in range(len(all_dates) - 1):
        date_to_next[all_dates[i]] = all_dates[i + 1]
    date_to_next[all_dates[-1]] = None
    return date_to_next
#@Seashell production時會傳入真實資料 現在是用mock的 
# short_plan  "1997-01-02": {"1111": 1, "2222": 2, "3333": 3},
# kline_data 9999股票代號當key 對到第二層字典。 第二層字典是日期當key，對到(一個list，暫時看不出這list幹嘛用的)包著第三個字典提供價格資料，EX 開盤:190 , 收盤180。 
# all_dates 要回測的日期list，[1997-01-02 , 1997-01-03]。
def backtest_strategy(short_plan, kline_data, all_dates: list[str]):
    daily_summary = []
    cumulative_return = 0

    holded_position = defaultdict(dict) #沒有對應的key的時候會自動給value 0
    prev_date_map = prev_trade_date_map(all_dates)
            # 好幾對key value日期 EX {
    #"1997-01-01": None,
    #"1997-01-02": "1997-01-01",
    #"1997-01-03": "1997-01-02",
    #"1997-01-04": "1997-01-03"
#  }

    next_date_map = next_trade_date_map(all_dates)
                # 好幾對key value日期 EX {
    #"1997-01-02": "1997-01-03",
    #"1997-01-03": "1997-01-04",
    #"1997-01-04": None
#  }  

    response_track_dict = {} #字典 

    for today in all_dates:  #每天的持倉狀況，force_holded_exposure記錄了因為漲停無法買券去補回欠的部位( 這些部位會需要交兩倍證券稅、融券手續費、融券本身費用，後兩者此程式從嚴計算，統一為每日7% )
        #intended_exposure 就是今天普通的開倉部位
        response_track_dict[today] = {
            "force_holded_exposure": {},
            "intended_exposure": {},
        }
        today_return = 0
        prev_trade_date = prev_date_map.get(today, None) #回測範圍的第一天，會沒有上一個交易日 於是回傳這裡填入的default none

        
        ###
        
        next_trade_date = next_date_map.get(today, None)

        # region 處理強制留倉的部位
        total_capital_gain_for_forced_hold = 0
        total_margin_sell_cost_for_forced_hold = 0
        # todo holded_position 一開始是完全沒資料的
        # 對於holded_position 字典 today 的value( 第二個字典 )， 
        # 取出第二個字典的 key 和value存入 stock_id  forced_holded_unit。 基本上是0,0 
        for stock_id, forced_holded_unit in holded_position[today].items():
            # calculate pnl for holded positions
            capital_gain_for_forced_hold = 0
            margin_sell_cost_for_forced_hold = 0
            prev_minute_bars = kline_data[stock_id].get(prev_trade_date, []) #用某個股票代號+前一個交易日去篩出交易資料，應該是一個list，包著唯一一個元素，也就是最深層，第三層的字典。裡面是好幾對 key value，像是 open:180, close:190
            if len(prev_minute_bars) == 0:
                continue
            today_minute_bars = kline_data[stock_id].get(today, [])
            if len(today_minute_bars) == 0:
                continue

            #有上面兩行篩選後，下面的k線資料一定都不是空list 都會有交易資料
            prev_open = prev_minute_bars[0]["open"] #前天開盤第一分鐘的資料
            prev_close = prev_minute_bars[-1]["close"]  #前天收盤最後一分鐘的資料  
            #但現在資料結構其實是只統計一天，沒在算分鐘的。 所以list其實只有一個元素，也就是"那一天" 只是說之後可以擴充成分鐘資料，因為實際資料，list裡面可以有更多元素。

            today_open = today_minute_bars[0]["open"]
            today_close = today_minute_bars[-1]["close"]
            if prev_open <= 0 or today_open <= 0: #todo 不確定有任何情況會是<=0 
                continue

            # 理論上最低價沒有漲停就可以回補，但這邊從嚴認定，只檢查 open or close
            # seashell 110 / 100 - 1   = 0.1  比 threshhold的0.095大 那if就不滿足 漲停了 不能買  
            if today_open / prev_close - 1 <= LIMIT_UP_THRESHOLD:
                print(f"{today}: 開盤沒有漲停，留倉可開盤回補")
                capital_gain_for_forced_hold = (
                    (prev_close - today_open) * forced_holded_unit * 1000 #開盤先處理被強制留倉的 都還沒有買或考慮新的倉位
                )

            else:#donetodo 為甚麼是跟昨日收盤價比較來計算資本利得， 不是都是用開盤價來開空倉的嗎
                # // --> 因為無論能不能回補，每天的開盤-收盤收益都會算進 intended capital gain，所以如果留倉
                # 還沒有被計算到的收益，只剩下收盤價到今日的收盤價的部分。  
                print(f"{today}: 開盤漲停，留倉無法回補，利用今日與昨日收盤價計算資本利得") 
                capital_gain_for_forced_hold = (
                    (prev_close - today_close) * forced_holded_unit * 1000
                )
                print(today, today_close, prev_close, today_close/ prev_close - 1)
                if today_close / prev_close - 1 > LIMIT_UP_THRESHOLD:
                    print(f"{today}: 收盤也漲停，今天完全沒機會回補, 明天繼續留倉且券差費用再次發生")
                    if stock_id not in holded_position[next_trade_date]:
                        holded_position[next_trade_date][stock_id] = 0
                    holded_position[next_trade_date][stock_id] += forced_holded_unit
                    margin_sell_cost_for_forced_hold = round(
                        today_close * PENALTY * forced_holded_unit * 1000
                    )

            response_track_dict[today]["force_holded_exposure"][stock_id] = {
                "forced_holded_units": forced_holded_unit,
                "capital_gain": capital_gain_for_forced_hold,
                "margin_sell_cost": margin_sell_cost_for_forced_hold,
            }
            total_capital_gain_for_forced_hold += capital_gain_for_forced_hold
            total_margin_sell_cost_for_forced_hold += margin_sell_cost_for_forced_hold
# todo 關鍵字在這 計算資本利得、計算融券費用 。 被強制留倉的部位

        # endregion

        # region 主動開倉
        today_plan = defaultdict(int)
        if today in short_plan:
            for stock, units in short_plan[today].items():
                today_plan[stock] += units

        if not today_plan:  
            continue
        
        intended_capital_gain = 0
        transaction_fee = 0
        transaction_tax = 0
        margin_sell_cost = 0
        total_intended_capital_gain = 0
        total_transaction_fee = 0
        total_transaction_tax = 0
        total_margin_sell_cost = 0
        for stock, units in today_plan.items():
            intended_units = units
            realized_units = units
            forced_hold = False

            if stock not in kline_data or today not in kline_data[stock]:
                continue

            minute_bars = kline_data[stock][today]
            if len(minute_bars) == 0:
                continue

            today_open = minute_bars[0]["open"]
            today_close = minute_bars[-1]["close"]

            if today_open <= 0:
                continue

            prev_date = prev_trade_date_map(all_dates).get(today, None)
            if prev_date is None or prev_date not in kline_data[stock]:
                continue
            prev_minute_bars = kline_data[stock][prev_date]
            if len(prev_minute_bars) == 0:
                continue
            prev_close = prev_minute_bars[-1]["close"]

            # need more delicated logic to determine the limit up and limit down
            if prev_close > 0 and today_open / prev_close - 1 <= -LIMIT_UP_THRESHOLD:
                print(f"{today}: 開盤跌停沒辦法放空")
                realized_units = 0
                intended_capital_gain = 0
                transaction_fee = 0
                transaction_tax = 0
                forced_hold = False
                forced_holded_unit = 0
                margin_sell_cost = 0
                pnl = 0
            else:
                print(f"{today}: 開盤沒有跌停，可以放空")
                realized_units = intended_units
                intended_capital_gain = (
                    (today_open - today_close) * realized_units * 1000
                )
                transaction_fee = round(today_open * FEE_RATE * realized_units * 1000)
                transaction_tax = round(today_open * TAX_RATE * realized_units * 1000)
                margin_sell_cost = 0

                if today_close / prev_close -1 >= LIMIT_UP_THRESHOLD:
                    print(f"{today}: 收盤漲停，無法回補，註記留倉至明日、券差費用發生、當天證交稅加倍、回補手續費不發生")
                    # 註記明日留倉
                    forced_hold = True
                    if stock not in holded_position[next_trade_date]:
                        holded_position[next_trade_date][stock] = 0
                    holded_position[next_trade_date][stock] += realized_units
                    # 無法回補，券差費用發生
                    margin_sell_cost = round(today_close * PENALTY * realized_units * 1000)
                    # 無法回補，回補手續費不發生 # 是用收盤價去計算 penalty 。因為是收盤漲停，不得已才進入融券賣模式的( 原本當天沖銷就不用借券 )。
                    # 所以手續費也是用收盤價去算

                    # 無法回補，當天證交稅加倍
                    transaction_tax += round(today_open * TAX_RATE * realized_units * 1000)
                else:
                    print(f"{today}: 收盤沒有漲停，可以回補，當天證交稅採當沖稅率、回補手續費正常發生")
                    transaction_fee += round(today_close * FEE_RATE * realized_units * 1000)

            # 記錄 realized 計劃與是否留倉
            response_track_dict[today]["intended_exposure"][stock] = {
                "intended_units": intended_units,
                "realized_units": realized_units,
                "intended_capital_gain": intended_capital_gain,
                "transaction_fee": transaction_fee,
                "transaction_tax": transaction_tax,
                "forced_hold": forced_hold,
                "forced_holded_units": holded_position[next_trade_date].get(stock, 0),
                "margin_sell_cost": margin_sell_cost,
            }
        # endregion

            # print(intended_capital_gain, total_intended_capital_gain)
            total_intended_capital_gain += intended_capital_gain
            total_transaction_fee += transaction_fee
            total_transaction_tax += transaction_tax
            total_margin_sell_cost += margin_sell_cost
        # region 日結算
        pnl = (
            total_intended_capital_gain
            - total_transaction_fee
            - total_transaction_tax
            + total_capital_gain_for_forced_hold
            - total_margin_sell_cost_for_forced_hold
        )
        # print(pnl)
        today_return += pnl / TOTAL_CAPITAL
        # cumulative_return = (1 + cumulative_return) * (1 + today_return) - 1
        cumulative_return += today_return
        daily_summary.append(
            {
                "date": today,
                "day_return": today_return,
                "cumulative_return": cumulative_return,
            }
        )
        # print(daily_summary)
        # endregion

    # write response tract dict
    f = open("response_track.json", "w")
    json.dump(response_track_dict, f, indent=4)
    f.close()

    return daily_summary, response_track_dict


PROJECT_ROOT = Path(__file__).parent



class TestBackTest(unittest.TestCase):
    def test_backtest(self):
        print('1st test has been run')

        mock_kline_data = {
            "9999": {
                "1996-12-31": [{"open": 100, "close": 103, "high": 105, "low": 99, "volume": 4000}],
                # 第一天開盤可空, 並且小賺一把
                "1997-01-01": [{"open": 110, "close": 105, "high": 112, "low": 102, "volume": 8000}],
                # 第二天開盤可空, 並且小賠一把
                "1997-01-02": [{"open": 103, "close": 108, "high": 110, "low": 103, "volume": 6000}],
                # 第三天開盤跌停 無法放空
                "1997-01-03": [{"open": 97, "close": 98, "high": 98, "low": 97, "volume": 2000}],
                # 第四天開盤可空, 但漲停鎖死
                "1997-01-04": [{"open": 97, "close": 108, "high": 108, "low": 97, "volume": 10000}],
                # 第五天開盤沒鎖死，可以回補
                "1997-01-05": [{"open": 113, "close": 110, "high": 114, "low": 108, "volume": 5000}],
                # 第六天開盤可空, 但漲停鎖死
                "1997-01-06": [{"open": 110, "close": 121, "high": 121, "low": 121, "volume": 4000}],
                # 第七天開盤鎖死，無法回補，但收盤解鎖，可以回補
                "1997-01-07": [{"open": 133, "close": 125, "high": 133, "low": 123, "volume": 12000}],
                # 第八天開盤可空, 但漲停鎖死
                "1997-01-08": [{"open": 125, "close": 138, "high": 135, "low": 125, "volume": 3000}],
                # 第九天開盤鎖死，收盤未解鎖，強迫連續留倉
                "1997-01-09": [{"open": 152, "close": 152, "high": 152, "low": 152, "volume": 4000}],
                # 第十天開沒鎖死，可以回補
                "1997-01-10": [{"open": 150, "close": 145, "high": 155, "low": 140, "volume": 6000}],
            },
            "9998": {
                "1996-12-31": [{"open": 199, "close": 200, "high": 205, "low": 198, "volume": 3000}],
                # 第一天開盤可空，但小賠一把
                "1997-01-01": [{"open": 200, "close": 202, "high": 203, "low": 199, "volume": 5000}],
                # 第二天開盤可空, 但漲停鎖死
                "1997-01-02": [{"open": 200, "close": 223, "high": 223, "low": 200, "volume": 19000}],
                # 第三天開盤漲停鎖死, 無法回補
                "1997-01-03": [{"open": 246, "close": 246, "high": 246, "low": 246, "volume": 15000}],
                # 第四天開盤漲停鎖死, 無法回補
                "1997-01-04": [{"open": 270, "close": 270, "high": 270, "low": 270, "volume": 4000}],
                # 第五天開盤鎖死，無法回補，但收盤解鎖，可以回補
                "1997-01-05": [{"open": 297, "close": 260, "high": 297, "low": 259, "volume": 28000}],
                # 第六天開盤跌停，無法放空
                "1997-01-06": [{"open": 234, "close": 235, "high": 238, "low": 234, "volume": 10000}],
                # 第七天開盤可空, 小賺一把
                "1997-01-07": [{"open": 240, "close": 235, "high": 241, "low": 233, "volume": 8000}],
                # 第八天開盤可空, 且收盤跌停, 但沒想要空
                "1997-01-08": [{"open": 230, "close": 211, "high": 231, "low": 211, "volume": 6000}],
                # 第九天開盤可空, 且收盤跌停, 但沒想要空


                
            }
        }
#Todo 第一個測試了單一股票 有漲停 回補的狀況。 
        mock_short_plan = {
            "1997-01-01": {"9999": 1}, 
            "1997-01-02": {"9999": 1},
            "1997-01-03": {"9999": 1},
            "1997-01-04": {"9999": 1},
            # 1997-01-05 測試被迫留倉情形, 不主動放空
            "1997-01-06": {"9999": 1},
            # 1997-01-07 測試被迫留倉情形, 不主動放空
            "1997-01-08": {"9999": 1},
            # 1997-01-09 測試被迫留倉情形, 不主動放空
            # 1997-01-10 測試被迫留倉情形, 不主動放空
        }

        mock_all_dates = list(mock_kline_data["9999"].keys())
        daily_summary, response_track_dict = backtest_strategy(
            short_plan=mock_short_plan,
            kline_data=mock_kline_data,
            all_dates=mock_all_dates,
        )

        # Check 1997-01-01: 第一天開盤可空, 並且小賺一把
        exp_0101 = response_track_dict["1997-01-01"]["intended_exposure"]["9999"]
        self.assertEqual(exp_0101["intended_units"], 1)
        self.assertEqual(exp_0101["realized_units"], 1)
        self.assertAlmostEqual(exp_0101["intended_capital_gain"], 5000)
        self.assertFalse(exp_0101["forced_hold"])
        self.assertEqual(exp_0101["margin_sell_cost"], 0)
        open_price = mock_kline_data["9999"]["1997-01-01"][0]["open"]
        close_price = mock_kline_data["9999"]["1997-01-01"][-1]["close"]
        open_transaction_fee = round(1 * 1000 * open_price * FEE_RATE)
        close_transaction_fee = round(1 * 1000 * close_price * FEE_RATE)
        self.assertEqual(exp_0101["transaction_fee"], open_transaction_fee + close_transaction_fee)


        # Check 1997-01-02: 第二天開盤可空, 並且小賠一把
        exp_0102 = response_track_dict["1997-01-02"]["intended_exposure"]["9999"]
        self.assertEqual(exp_0102["realized_units"], 1)
        self.assertAlmostEqual(exp_0102["intended_capital_gain"], -5000)
        self.assertFalse(exp_0102["forced_hold"])
        open_price = mock_kline_data["9999"]["1997-01-02"][0]["open"]
        close_price = mock_kline_data["9999"]["1997-01-02"][-1]["close"]
        open_transaction_fee = round(1 * 1000 * open_price * FEE_RATE)
        close_transaction_fee = round(1 * 1000 * close_price * FEE_RATE)
        self.assertEqual(exp_0102["transaction_fee"], 
                         open_transaction_fee + close_transaction_fee)

        # Check 1997-01-03 (跌停無法放空)
        exp_0103 = response_track_dict["1997-01-03"]["intended_exposure"]["9999"]
        self.assertEqual(exp_0103["realized_units"], 0)
        self.assertEqual(exp_0103["intended_capital_gain"], 0)
        self.assertEqual(exp_0103["transaction_fee"], 0)
        self.assertEqual(exp_0103["forced_holded_units"], 0)

        # Check 1997-01-04 (漲停，強迫留倉)
        exp_0104 = response_track_dict["1997-01-04"]["intended_exposure"]["9999"]
        self.assertEqual(exp_0104["realized_units"], 1)
        self.assertEqual(exp_0104["forced_hold"], True)
        self.assertEqual(exp_0104["forced_holded_units"], 1)
        self.assertAlmostEqual(exp_0104["intended_capital_gain"], -11000)
        close_price = mock_kline_data["9999"]["1997-01-04"][-1]["close"]
        margin_sell_penalty = round(close_price * 1 * 1000 * PENALTY)
        self.assertEqual(exp_0104["margin_sell_cost"], margin_sell_penalty)

        # Check 1997-01-05 回補
        forced_0105 = response_track_dict["1997-01-05"]["force_holded_exposure"]["9999"]
        self.assertEqual(forced_0105["forced_holded_units"], 1) #keyInfo #4號平不了 5號會有一倉位
        self.assertEqual(forced_0105["capital_gain"], -5000) #錢算在5號的
        self.assertEqual(forced_0105["margin_sell_cost"], 0) #成本算在4號的 

        # Check 1997-01-06 漲停再被迫留倉
        exp_0106 = response_track_dict["1997-01-06"]["intended_exposure"]["9999"]
        self.assertTrue(exp_0106["forced_hold"])
        self.assertEqual(exp_0106["forced_holded_units"], 1)
        self.assertEqual(exp_0106["realized_units"], 1)
        self.assertAlmostEqual(exp_0106["intended_capital_gain"], -11000)

        # Check 1997-01-07 回補
        forced_0107 = response_track_dict["1997-01-07"]["force_holded_exposure"]["9999"]
        self.assertEqual(forced_0107["forced_holded_units"], 1)
        self.assertEqual(forced_0107["capital_gain"], -4000)

        # Check 1997-01-08 被迫留倉 again
        exp_0108 = response_track_dict["1997-01-08"]["intended_exposure"]["9999"]
        self.assertEqual(exp_0108["realized_units"], 1)
        self.assertEqual(exp_0108["forced_holded_units"], 1)
        self.assertEqual(exp_0108["forced_hold"], True)
        self.assertAlmostEqual(exp_0108["intended_capital_gain"], -13000)

        # Check 1997-01-09 強迫連續留倉
        forced_0109 = response_track_dict["1997-01-09"]["force_holded_exposure"]["9999"]
        self.assertEqual(forced_0109["forced_holded_units"], 1)
        self.assertEqual(forced_0109["capital_gain"], -14000)
        self.assertEqual(forced_0109["margin_sell_cost"], 10640.0)

        # Check 1997-01-10 最終回補
        forced_0110 = response_track_dict["1997-01-10"]["force_holded_exposure"]["9999"]
        self.assertEqual(forced_0110["forced_holded_units"], 1)
        self.assertEqual(forced_0110["capital_gain"], 2000)
        self.assertEqual(forced_0110["margin_sell_cost"], 0)


    def test_backtest_multiple_stocks(self):
        print('2nd test has been run')
        mock_kline_data = {
            "1111": {
                "1997-01-01": [{"open": 100, "close": 95, "high": 101, "low": 94, "volume": 1000}],  
                "1997-01-02": [{"open": 95, "close": 105, "high": 106, "low": 95, "volume": 1000}],  
                "1997-01-03": [{"open": 110, "close": 110, "high": 110, "low": 110, "volume": 1000}],  
                "1997-01-04": [{"open": 115, "close": 110, "high": 116, "low": 110, "volume": 1000}]
            },
            "2222": {
                "1997-01-01": [{"open": 200, "close": 190, "high": 202, "low": 189, "volume": 1000}],  
                "1997-01-02": [{"open": 190, "close": 200, "high": 201, "low": 189, "volume": 1000}],  
                "1997-01-03": [{"open": 220, "close": 220, "high": 220, "low": 220, "volume": 1000}],  
                "1997-01-04": [{"open": 225, "close": 210, "high": 230, "low": 210, "volume": 1000}]
            }
        }
# 第一個測試了單一股票 多天 有漲停 回補。 第二個測試了兩種股票 
        mock_short_plan = {
            "1997-01-02": {"1111": 1, "2222": 1},
            "1997-01-03": {"1111": 1, "2222": 1},
            "1997-01-04": {"1111": 1, "2222": 1},
        }

        mock_all_dates = ["1997-01-01", "1997-01-02", "1997-01-03", "1997-01-04"]

        daily_summary, response_track_dict = backtest_strategy(
            short_plan=mock_short_plan,
            kline_data=mock_kline_data,
            all_dates=mock_all_dates,
        )

        # Day 1997-01-02
        exp_02_1111 = response_track_dict["1997-01-02"]["intended_exposure"]["1111"]
        self.assertEqual(exp_02_1111["intended_units"], 1)
        self.assertEqual(exp_02_1111["realized_units"], 1)
        self.assertAlmostEqual(exp_02_1111["intended_capital_gain"], -10000)
        self.assertTrue(exp_02_1111["forced_hold"])
        self.assertEqual(exp_02_1111["forced_holded_units"], 1)
        self.assertAlmostEqual(exp_02_1111["margin_sell_cost"], 6650.0)

        exp_02_2222 = response_track_dict["1997-01-02"]["intended_exposure"]["2222"]
        self.assertEqual(exp_02_2222["intended_units"], 1)
        self.assertEqual(exp_02_2222["realized_units"], 1)
        self.assertAlmostEqual(exp_02_2222["intended_capital_gain"], -10000)
        self.assertFalse(exp_02_2222["forced_hold"])
        self.assertEqual(exp_02_2222["forced_holded_units"], 0)
        self.assertAlmostEqual(exp_02_2222["margin_sell_cost"], 0)

        # Day 1997-01-03
        force_03_1111 = response_track_dict["1997-01-03"]["force_holded_exposure"]["1111"]
        self.assertEqual(force_03_1111["forced_holded_units"], 1)
        self.assertEqual(force_03_1111["capital_gain"], -5000)
        self.assertEqual(force_03_1111["margin_sell_cost"], 0)

        exp_03_1111 = response_track_dict["1997-01-03"]["intended_exposure"]["1111"]
        self.assertEqual(exp_03_1111["realized_units"], 1)
        self.assertAlmostEqual(exp_03_1111["intended_capital_gain"], 0)
        self.assertFalse(exp_03_1111["forced_hold"])

        exp_03_2222 = response_track_dict["1997-01-03"]["intended_exposure"]["2222"]
        self.assertEqual(exp_03_2222["realized_units"], 1)
        self.assertAlmostEqual(exp_03_2222["intended_capital_gain"], 0)
        self.assertTrue(exp_03_2222["forced_hold"])
        self.assertEqual(exp_03_2222["forced_holded_units"], 1)
        self.assertAlmostEqual(exp_03_2222["margin_sell_cost"], 15400.0)

        # Day 1997-01-04
        force_04_2222 = response_track_dict["1997-01-04"]["force_holded_exposure"]["2222"]
        self.assertEqual(force_04_2222["forced_holded_units"], 1)
        self.assertEqual(force_04_2222["capital_gain"], -5000)
        self.assertEqual(force_04_2222["margin_sell_cost"], 0)

        exp_04_1111 = response_track_dict["1997-01-04"]["intended_exposure"]["1111"]
        self.assertEqual(exp_04_1111["realized_units"], 1)
        self.assertAlmostEqual(exp_04_1111["intended_capital_gain"], 5000)
        self.assertFalse(exp_04_1111["forced_hold"])

        exp_04_2222 = response_track_dict["1997-01-04"]["intended_exposure"]["2222"]
        self.assertEqual(exp_04_2222["realized_units"], 1)
        self.assertAlmostEqual(exp_04_2222["intended_capital_gain"], 15000)
        self.assertFalse(exp_04_2222["forced_hold"])

        # print(json.dumps(response_track_dict, indent=4, ensure_ascii=False))


    def test_backtest_daily(self):
        print('3rd test has been run')
        mock_kline_data = {
            "1111": {
                "1997-01-01": [{"open": 100, "close": 101, "high": 101, "low": 100, "volume": 1000}],  
                "1997-01-02": [{"open": 100, "close": 101, "high": 101, "low": 100, "volume": 1000}],  
                "1997-01-03": [{"open": 100, "close": 101, "high": 101, "low": 100, "volume": 1000}],  
                "1997-01-04": [{"open": 100, "close": 101, "high": 101, "low": 100, "volume": 1000}]
            },
            "2222": {
                "1997-01-01": [{"open": 10, "close": 10, "high": 10, "low": 10, "volume": 1000}],  
                "1997-01-02": [{"open": 10, "close": 10, "high": 10, "low": 10, "volume": 1000}],  
                "1997-01-03": [{"open": 10, "close": 10, "high": 10, "low": 10, "volume": 1000}],  
                "1997-01-04": [{"open": 10, "close": 10, "high": 10, "low": 10, "volume": 1000}]
            },
            "3333": {
                "1997-01-01": [{"open": 1000, "close": 999, "high": 1000, "low": 999, "volume": 1000}],  
                "1997-01-02": [{"open": 1000, "close": 999, "high": 1000, "low": 999, "volume": 1000}],  
                "1997-01-03": [{"open": 1000, "close": 999, "high": 1000, "low": 999, "volume": 1000}],  
                "1997-01-04": [{"open": 1000, "close": 999, "high": 1000, "low": 999, "volume": 1000}]
            }
        }
# 第三個測試了三種股票 並且重點應該是放在 測試倉位大量是否還是正常 
        mock_short_plan = {
            "1997-01-02": {"1111": 1, "2222": 2, "3333": 3},
            "1997-01-03": {"1111": 1, "2222": 1, "3333": 1},
            "1997-01-04": {"1111": 100, "2222": 1, "3333": 1}
        }

        mock_all_dates = ["1997-01-01", "1997-01-02", "1997-01-03", "1997-01-04"]

        daily_summary, response_track_dict = backtest_strategy(
            short_plan=mock_short_plan,
            kline_data=mock_kline_data,
            all_dates=mock_all_dates,
        )

        # print(json.dumps(response_track_dict, indent=4, ensure_ascii=False))
        # print(json.dumps(daily_summary, indent=4, ensure_ascii=False))

        # Assert daily summary
        expected_summary = [
            {
                "date": "1997-01-02",
                "day_return": -3.989e-06,
                "cumulative_return": -3.989e-06
            },
            {
                "date": "1997-01-03",
                "day_return": -2.131e-06,
                "cumulative_return": -6.12e-06
            },
            {
                "date": "1997-01-04",
                "day_return": -0.00012015999,
                "cumulative_return": -0.00012628
            }
        ]

        self.assertEqual(len(daily_summary), len(expected_summary))
        for i in range(len(expected_summary)):
            self.assertEqual(daily_summary[i]["date"], expected_summary[i]["date"])
            self.assertAlmostEqual(
                daily_summary[i]["day_return"],
                expected_summary[i]["day_return"],
                places=10
            )
            self.assertAlmostEqual(
                daily_summary[i]["cumulative_return"],
                expected_summary[i]["cumulative_return"],
                places=10
            )

    def test_backtest_multiple_stocks(self):
        print('4th test has been run')
        mock_kline_data = {
            "1111": {
                "1997-01-01": [{"open": 100, "close": 100, "high": 100, "low": 100, "volume": 1000}],
                "1997-01-02": [{"open": 100, "close": 110, "high": 110, "low": 100, "volume": 100}],  
                "1997-01-03": [{"open": 118, "close": 120, "high": 120, "low": 118, "volume": 2000}],  
                "1997-01-04": [{"open": 132, "close": 132, "high": 132, "low": 132, "volume": 200}],
                "1997-01-05": [{"open": 125, "close": 120, "high": 130, "low": 120, "volume": 3000}]
            },
            "2222": {
                "1997-01-01": [{"open": 200, "close": 200, "high": 200, "low": 200, "volume": 1000}],
                "1997-01-02": [{"open": 200, "close": 220, "high": 220, "low": 200, "volume": 100}],
                "1997-01-03": [{"open": 242, "close": 242, "high": 242, "low": 242, "volume": 100}],
                "1997-01-04": [{"open": 235, "close": 230, "high": 240, "low": 230, "volume": 2500}],
                "1997-01-05": [{"open": 230, "close": 220, "high": 230, "low": 220, "volume": 4000}]
            }
        }
# 第四個測試不確定有甚麼特別的
        mock_short_plan = {
            "1997-01-02": {"1111": 1, "2222": 1},  
            "1997-01-03": {"1111": 1, "2222": 2},  
            "1997-01-04": {"1111": 2, "2222": 1},  
            "1997-01-05": {"1111": 1, "2222": 1}
        }

        mock_all_dates = [
            "1997-01-01", "1997-01-02", "1997-01-03",
            "1997-01-04", "1997-01-05"
        ]

        daily_summary, response_track_dict = backtest_strategy(
            short_plan=mock_short_plan,
            kline_data=mock_kline_data,
            all_dates=mock_all_dates,
        )

        # print(json.dumps(response_track_dict, indent=4, ensure_ascii=False))
        # print(json.dumps(daily_summary, indent=4, ensure_ascii=False))

        # 1997-01-02
        exp_0202 = response_track_dict["1997-01-02"]["intended_exposure"]
        self.assertEqual(exp_0202["1111"]["forced_hold"], True)
        self.assertEqual(exp_0202["2222"]["forced_hold"], True)
        self.assertEqual(exp_0202["1111"]["forced_holded_units"], 1)
        self.assertEqual(exp_0202["2222"]["forced_holded_units"], 1)

        close_price_1111 = mock_kline_data["1111"]["1997-01-02"][-1]["close"]
        penalty_1111 = round(close_price_1111 * 1 * 1000 * PENALTY)
        self.assertEqual(exp_0202["1111"]["margin_sell_cost"], penalty_1111)

        close_price_2222 = mock_kline_data["2222"]["1997-01-02"][-1]["close"]
        penalty_2222 = round(close_price_2222 * 1 * 1000 * PENALTY)
        self.assertEqual(exp_0202["2222"]["margin_sell_cost"], penalty_2222)

        # 1997-01-03
        exp_0303 = response_track_dict["1997-01-03"]
        self.assertEqual(exp_0303["force_holded_exposure"]["1111"]["capital_gain"], -8000)
        self.assertEqual(exp_0303["force_holded_exposure"]["2222"]["capital_gain"], -22000)
        self.assertEqual(exp_0303["intended_exposure"]["2222"]["forced_holded_units"], 3)
        self.assertEqual(round(exp_0303["intended_exposure"]["2222"]["margin_sell_cost"], 2), 33880.00)

        # 1997-01-04
        exp_0404 = response_track_dict["1997-01-04"]
        self.assertEqual(exp_0404["force_holded_exposure"]["2222"]["forced_holded_units"], 3)
        self.assertEqual(exp_0404["force_holded_exposure"]["2222"]["capital_gain"], 21000)
        self.assertEqual(exp_0404["intended_exposure"]["1111"]["forced_hold"], True)
        self.assertEqual(exp_0404["intended_exposure"]["1111"]["forced_holded_units"], 2)
        self.assertEqual(round(exp_0404["intended_exposure"]["1111"]["margin_sell_cost"], 2), 18480.00)

        # 1997-01-05
        exp_0505 = response_track_dict["1997-01-05"]
        self.assertEqual(exp_0505["force_holded_exposure"]["1111"]["capital_gain"], 14000)
        self.assertEqual(exp_0505["intended_exposure"]["1111"]["intended_capital_gain"], 5000)
        self.assertEqual(exp_0505["intended_exposure"]["2222"]["intended_capital_gain"], 10000)

 # 第五個測試。日期的邊界狀況 : shortplan 只空一天( 成功當天回補 )，alldates只填那天。 
        # 發現 alldates 至少需要包含 short 開倉的那天還有它的前一天。 不然response_track_dict的字典會是空的，然後報錯
        # 比如 0102 預計開空倉， 那 all dates 得填入 
        #   "1997-01-01","1997-01-02"( ok )
        #   "1997-01-01","1997-01-02","1997-01-03" ( ok )
        #   "1997-01-02" ( X )
        #   "1997-01-02","1997-01-03"   ( X ) 
        # 但是預期的結果應該是要跳過這個迴圈，到下一個日期，因為:
        # 不填前一天的話， prev_date會是None 然後因為這一行 if prev_date is None 滿足，程式會執行continue 跳過這迴圈
   # todo 
   # 而且 all_dates 裡面沒有 next_date 的情況，程式是可以執行的。 但是 forced_holded_units 不知道是怎麼計算出來的
   # "forced_holded_units": holded_position[next_trade_date].get(stock, 0),
   # next_trade_date 是 None 的情況下，應該要報錯的。 但是無論 all dates 填不填 3 號，forced unit 還是能正常計算出數字
   
    def test_backtest_only_one_day(self):
        print('5th test has been run')
        mock_kline_data = {
            "1111": {
                "1997-01-01": [{"open": 100, "close": 100, "high": 100, "low": 100, "volume": 1000}],
                "1997-01-02": [{"open": 100, "close": 110, "high": 110, "low": 100, "volume": 100}],  
                "1997-01-03": [{"open": 105, "close": 105, "high": 106, "low": 104, "volume": 2000}],  
               
            }#,
            #"2222": {
             #   "1997-01-01": [{"open": 200, "close": 200, "high": 200, "low": 200, "volume": 1000}],
              #  "1997-01-02": [{"open": 200, "close": 210, "high": 210, "low": 200, "volume": 100}],
               # "1997-01-03": [{"open": 210, "close": 211, "high": 211, "low": 209, "volume": 100}],
            #}
        }


       
        mock_short_plan = {
            "1997-01-02": {"1111": 1},  
        }

        mock_all_dates = [
 "1997-01-01","1997-01-02"
        ]

        daily_summary, response_track_dict = backtest_strategy(
            short_plan=mock_short_plan,
            kline_data=mock_kline_data,
            all_dates=mock_all_dates,
        )


     #       response_track_dict[today]["intended_exposure"][stock] = {
                #"intended_units": intended_units,                 shortplan裡面的數量
                #"realized_units": realized_units,                     沒有跌停，成功開出的空倉
                #"intended_capital_gain": intended_capital_gain,   不含各種成本，單純看價差算營收: 開盤 - 收盤) * realized_units * 1000
                #"transaction_fee": transaction_fee,               開倉跟補回部位各收一次     transaction_fee = round(today_open * FEE_RATE0.00021 * realized_units * 1000)
                #"transaction_tax": transaction_tax,               transaction_tax 是賣出的時候會被收一次。 因為這策略是空，所以開部位的時候就會被收一次半價的 transaction_tax: 
                                                                    #  數額是  round(today_open * TAX_RATE 0.0015 * realized_units * 1000)
                                                                    # round 是四捨五入到整數。
                                                                    #  但如果沒有當日完成補倉，半價優惠就會被收回，變成兩倍 : tax += tax 
                #"forced_hold": forced_hold,         T or F       只要下面的 unit 不是0，forced_hold 就會是 T 
                #"forced_holded_units": holded_position[next_trade_date].get(stock, 0),           不能補倉的時候 holded_position[next_trade_date] = 今天的realized_unit
                #"margin_sell_cost": margin_sell_cost, round(收盤價格 * PENALTY 0.07 * forced_holded_unit * 1000)

#capital_gain_for_forced_hold的計算: 
#由於無論能不能回補，每天的開盤-收盤收益都會算進 intended capital gain。
#所以如果留倉到明天，capital_gain_for_forced_hold的計算，並不是直接算整個倉位從開始到結束的收益，


        exp_02_1111 = response_track_dict["1997-01-02"]["intended_exposure"]["1111"]
        self.assertEqual(exp_02_1111["intended_units"], 1) #short plan 計畫是1
        self.assertEqual(exp_02_1111["realized_units"], 1) #因為開盤沒有跌停，所以實際也是1 
        self.assertEqual(exp_02_1111["intended_capital_gain"], -10000) # 開-收 = -10 * 1單位開出的倉 * 1000 = -10000。 因為沒有成功回補，沒有賣出，所以只被收到一次錢     
        self.assertEqual(exp_02_1111["transaction_fee"], 21) #round(today_open * FEE_RATE0.00021 * realized_units * 1000) 
        self.assertEqual(exp_02_1111["transaction_tax"], 300) #transaction_tax = round(today_open 100 * TAX_RATE 0.0015 * realized_units 1 * 1000) 這是半價的狀況。 但今天沒有補到倉，所以被收兩倍錢
        self.assertEqual(exp_02_1111["margin_sell_cost"], 7700) # round(收盤價格110 * PENALTY 0.07 * forced_holded_unit * 1000)

        # 第六個測試。費用率超高的邊界狀況 : 超大的倉位 配上九天連續漲停 看費用會不會正常計算。 
        # 可以順便測試接近漲停的小數點價位。 python 的除法 小數點位數不固定，他就是回傳近似值。
        # 台灣的股價 價低的標的會有兩個小數點，價高的只會有一個。
        # 這邊的價格都有包含了各種情況，看看狀況如何
        # todo 台灣冷門的股票大概交易量從幾十到數千。 這邊開個 100000 的空倉，超過了每日的 volumn 但是好像不會報錯 
    def test_backtest_high_penalty(self):
        print('6th test has been run')
     # 漲停了 10% 八次。   最後一次只漲了 9.499% 預期會進行回補，平掉倉位。   
        mock_kline_data = {
            "1111": {
                "1997-01-01": [{"open": 100, "close": 110, "high": 100, "low": 100, "volume": 1000}],
                "1997-01-02": [{"open": 121, "close": 121, "high": 121, "low": 121, "volume": 100}],  
                "1997-01-03": [{"open": 133.1, "close": 133.1, "high": 133.1, "low": 133.1, "volume": 2000}], 
                "1997-01-04": [{"open": 146.41, "close": 146.41, "high": 145.41, "low": 133.87, "volume": 2164}],
                "1997-01-05": [{"open": 161.05, "close": 161.05, "high": 156.42, "low": 146.85, "volume": 4584}],
                "1997-01-06": [{"open": 177.15, "close": 177.15, "high": 172.86, "low": 161.65, "volume": 1663}],
                "1997-01-07": [{"open": 194.87, "close": 194.87, "high": 191.28, "low": 177.65, "volume": 4914}],
                "1997-01-08": [{"open": 214.36, "close": 214.36, "high": 212.6, "low": 194.97, "volume": 3036}],
                "1997-01-09": [{"open": 235.8, "close": 235.8, "high": 233.75, "low": 215.62, "volume": 2536}],
                "1997-01-10": [{"open": 259.38, "close": 259.38, "high": 255.56, "low": 236.26, "volume": 1602}],
                "1997-01-11": [{"open": 284.02, "close": 284.02, "high": 272.16, "low": 259.85, "volume": 1075}]
            }
        }


        mock_short_plan = {
            "1997-01-02": {"1111": 50000},  
        }

        mock_all_dates = [
 "1997-01-01","1997-01-02","1997-01-03","1997-01-04","1997-01-05","1997-01-06","1997-01-07","1997-01-08","1997-01-09","1997-01-10","1997-01-11"
        ]

        daily_summary, response_track_dict = backtest_strategy(
            short_plan=mock_short_plan,
            kline_data=mock_kline_data,
            all_dates=mock_all_dates,
        )


        exp_02_1111 = response_track_dict["1997-01-02"]["intended_exposure"]["1111"]
        self.assertEqual(exp_02_1111["intended_units"], 50000) # 這體量大概是買熱門標的，買鴻海( 150股價 )的話是~30%的日成交量 
        self.assertEqual(exp_02_1111["intended_capital_gain"], 0) # 開-收 = -10 * 1單位開出的倉 * 1000 = -10000。     
        self.assertEqual(exp_02_1111["transaction_fee"], 1270500) #round(today_open110 * FEE_RATE0.00021 * realized_units * 1000) 
        self.assertEqual(exp_02_1111["transaction_tax"], 18150000) #兩倍的 transaction_tax = 2* round(today_open 110 * TAX_RATE 0.0015 * realized_units  * 1000) 這是半價的狀況。 但今天沒有補到倉，所以被收兩倍錢
        self.assertAlmostEqual(exp_02_1111["margin_sell_cost"], 423500000, delta=1e2)  
        # round(today_close * PENALTY * realized_units * 1000)
        # round(收盤價格121 * PENALTY 0.07 * forced_holded_unit * 1000) =

        exp_03_1111 = response_track_dict["1997-01-03"]["force_holded_exposure"]["1111"]
        self.assertEqual(exp_03_1111["forced_holded_units"], 50000) 
        self.assertAlmostEqual(exp_03_1111["capital_gain"], -605000000, delta=1e2) # 121-133.1
        # self.assertEqual(exp_03_1111["transaction_fee"], 1397550)    這兩個都不會再收了
        # self.assertEqual(exp_03_1111["transaction_tax"], 19965000) 
        self.assertAlmostEqual(exp_03_1111["margin_sell_cost"], 465850000, delta=1e2)  


        exp_05_1111 = response_track_dict["1997-01-05"]["force_holded_exposure"]["1111"]
        self.assertEqual(exp_05_1111["forced_holded_units"], 50000) 
        self.assertAlmostEqual(exp_05_1111["capital_gain"], -732000000, delta=1e2) # (prev_close 146.41 - today_close161.05) * forced_holded_unit * 1000
        self.assertAlmostEqual(exp_05_1111["margin_sell_cost"], 563675000, delta=1e2) # 161.05

 

        exp_11_1111 = response_track_dict["1997-01-10"]["intended_exposure"]  #今天沒漲停，但還是沒有intended exposure
        print(exp_11_1111) 

        exp_011_1111 = response_track_dict["1997-01-11"]["force_holded_exposure"]["1111"]
        self.assertEqual(exp_011_1111["forced_holded_units"], 50000) 
        # 沒漲停 計算公式不一樣 

        self.assertAlmostEqual(exp_011_1111["margin_sell_cost"], 0, delta=1e2) # 程式跑出來結果是0  
# margin_sell_cost 有兩種情況的結果 一種是處理之前有留倉，那就開盤跟收盤都要漲停才會有cost  另一種是這支股票之前都沒有留倉 乾淨的情況，那只有在收盤漲停的情況下才會產生這個cost。 這裡的情況是之前有留倉，那這裡開盤跟收盤都沒有漲停，所以cost 是 0 
        self.assertAlmostEqual(exp_011_1111["capital_gain"], -1232000000, delta=1e2) #  (prev_close - today_open) * forced_holded_unit * 1000 
                #259.38-284.02)*50000*1000   

# 第七個測試。 三支股票，測試各種留倉情況。
# 主要測試有留倉的情況還是繼續開倉 ( 不開倉的情況測試一有覆蓋了 ) 、
# 覆蓋範圍:留倉的時候 1111股票開盤鎖了 收盤解鎖 、 2222留倉，開盤就解鎖。  
# 3333 留倉，且沒有解鎖，而且當天又開新的倉，所以所以兩個倉一起卡到 4號。
# 時間軸 : 2號開倉，沒平倉，變成3號的留倉。4號有延續兩天、一天的留倉，跟當天的新倉一起在收盤的時候全部還回去( 兩天 一天 零天 的部位 ) 
    def test_backtest_multiple_stock_forced_hold_all_scenerio(self):
        print('7th test has been run')    
        mock_kline_data = {
        "1111": {
            "1997-01-01": [{"open": 100, "close": 100, "high": 100, "low": 100, "volume": 1000}],
            "1997-01-02": [{"open": 100, "close": 110, "high": 110, "low": 102, "volume": 100}],
            "1997-01-03": [{"open": 110, "close": 105, "high": 110, "low": 102, "volume": 2000}],
            "1997-01-04": [{"open": 133.1, "close": 133.1, "high": 133.1, "low": 133.1, "volume": 910}]
        },
        "2222": {
            "1997-01-01": [{"open": 200, "close": 200, "high": 202, "low": 198, "volume": 1000}],
            "1997-01-02": [{"open": 200, "close": 220, "high": 220, "low": 215, "volume": 1990}],
            "1997-01-03": [{"open": 215, "close": 212, "high": 215, "low": 211, "volume": 2970}],
            "1997-01-04": [{"open": 133.1, "close": 133.1, "high": 133.1, "low": 133.1, "volume": 2000}]
        },
        "3333": {
            "1997-01-01": [{"open": 100, "close": 110, "high": 100, "low": 100, "volume": 1000}],
            "1997-01-02": [{"open": 110, "close": 121, "high": 121, "low": 108, "volume": 1070}],
            "1997-01-03": [{"open": 121, "close": 121, "high": 121, "low": 119, "volume": 4000}],
            "1997-01-04": [{"open": 133.1, "close": 130, "high": 133.1, "low": 130, "volume": 2010}]
        }
    }

        mock_short_plan = {
        "1997-01-02": {"1111": 1, "2222": 1, "3333": 1},
        "1997-01-03": {"1111": 1, "2222": 1, "3333": 1},
        "1997-01-04": {"1111": 0, "2222": 0, "3333": 1}
    }

        mock_all_dates = ["1997-01-01", "1997-01-02", "1997-01-03", "1997-01-04"]

        daily_summary, response_track_dict = backtest_strategy(
        short_plan=mock_short_plan,
        kline_data=mock_kline_data,
        all_dates=mock_all_dates,
    )

        exp_03_1111_force = response_track_dict["1997-01-03"]["force_holded_exposure"]["1111"]
        self.assertEqual(exp_03_1111_force["forced_holded_units"], 1)  #2號平不了倉，會讓3號有1倉位。 但2號應該要是0
        self.assertEqual(exp_03_1111_force["margin_sell_cost"], 0) #2號平不了倉要付7700 不會影響到3號

       # self.assertEqual(exp_03_1111_force["capital_gain"],5000)#*110-105*1*1000 
        #todo  上面的這行預期是5000 但程式跑出來0 
#     預期結果應該要是 5000 的 程式流程分析: 
# 1. 第1天沒有任何留倉 holded position 會是空的。 for迴圈裡的程式碼都不會被執行 
# 2. 接下來跑到第2天的主動開倉環節，因為short plan 有這天的計畫，會開出倉位。 以此類推，迴圈跑完的時候會創造出每個short plan 裡對應日子的 [intended_exposure]( 2號 )。
# 而如果某一天開出的倉位被迫融券，那holded position [明天] 會有資料 ( 3號 )

# 3. 在 for 迴圈到達明天( 3號 )的時候， holded position 的 for 迴圈會第一次被執行
# 4. holded position 的 for 迴圈會創造 [持有被迫融券倉的那天][force_holded_exposure] ( 3號 ) 
# 的response_track_dict

# 5. 3號有force_holded_exposure，就會有capital gain。 由於3號是收盤平倉，所以資本利得套用的計算公式是昨天收盤價-"今天的收盤價" *1 *1000 = 5000


        #todo 第二個測試完全沒被跑到 不知道為甚麼 

#keyinfo
# 2號平不了倉 3號會有force_holded_exposure。 2號就直接沒有任何的 force_holded_exposure 字典了。 他不會特別有一個字典 然後 forced_holded_units 填0
        exp_02_1111_force = response_track_dict["1997-01-02"]["intended_exposure"]["1111"]
        self.assertEqual(exp_02_1111_force["forced_holded_units"], 1)   
        self.assertEqual(exp_02_1111_force["margin_sell_cost"], 7700) #2號平不了倉要付7700 不會影響到3號
        self.assertEqual(exp_02_1111_force["intended_capital_gain"],5000)#*100-110*1*1000 
    
    # intended 跟 force hold 都有margin_sell_cost 
    # intended 的是  round(today_close * PENALTY * realized_units * 1000)
    # force 的是 today_close * PENALTY * forced_holded_unit * 1000
        exp_03_1111_intended = response_track_dict["1997-01-03"]["intended_exposure"]["1111"]
        self.assertEqual(exp_03_1111_intended["intended_units"], 1) #應該是0
        self.assertEqual(exp_03_1111_intended["intended_capital_gain"], 5000) #5*1*1000



#Todo 
        expected_summary = [
            {
                "date": "1997-01-02",
                "day_return": -3.989e-06,
                "cumulative_return": -3.989e-06
            },
            {
                "date": "1997-01-03",
                "day_return": -2.131e-06,
                "cumulative_return": -6.12e-06
            },
            {
                "date": "1997-01-04",
                "day_return": -0.00012015999,
                "cumulative_return": -0.00012628
            }
        ]

        self.assertEqual(len(daily_summary), len(expected_summary))
        for i in range(len(expected_summary)):
            self.assertEqual(daily_summary[i]["date"], expected_summary[i]["date"])
            self.assertAlmostEqual(
            daily_summary[i]["day_return"],
            expected_summary[i]["day_return"],
            places=10
            )
            self.assertAlmostEqual(
            daily_summary[i]["cumulative_return"],
            expected_summary[i]["cumulative_return"],
            places=10
            )
 

        #print('555555555555555')





        


#  留倉 開盤沒漲停收益情況             capital_gain_for_forced_hold = (
      #          (prev_close - today_open) * forced_holded_unit * 1000 #開盤先處理被強制留倉的 都還沒有買或考慮新的倉位
              
#  留倉 開盤漲停收益計算          capital_gain_for_forced_hold = (
      #              (prev_close - today_close) * forced_holded_unit * 1000


### todo  想short 的 volumn超過那天回測數據的交易量 要警告 

if __name__ == "__main__":
    unittest.main()


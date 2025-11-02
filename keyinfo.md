python "backtest.py"


2號開倉 收盤漲停 卡住 無法平倉。  3號就會有留倉

程式流程: 
1. 第1天沒有任何留倉 holded position 會是空的。 for迴圈裡的程式碼都不會被執行 
2. 接下來跑到第2天的主動開倉環節，因為short plan 有這天的計畫，會開出倉位。 以此類推，迴圈跑完的時候會創造出每個short plan 裡對應日子的 [intended_exposure]( 2號 )。
而如果某一天開出的倉位被迫融券，那holded position [明天] 會有資料 ( 3號 )

3. 在 for 迴圈到達明天( 3號 )的時候， holded position 的 for 迴圈會第一次被執行
4. holded position 的 for 迴圈會創造 [持有被迫融券倉的那天][force_holded_exposure] ( 3號 ) 
的response_track_dict

2.1 主動開倉環節，在2號 loop 過所有預計要開倉的股票代號，並且算出2號由所有股票帶來的 today's return

            response_track_dict[today]["intended_exposure"][stock] = {
                "intended_units": intended_units,
                "realized_units": realized_units,
                "intended_capital_gain": intended_capital_gain,
                "transaction_fee": transaction_fee,        // 平倉 開倉都會收一次
                "transaction_tax": transaction_tax,
                "forced_hold": forced_hold,
                "forced_holded_units": holded_position[next_trade_date].get(stock, 0),
                "margin_sell_cost": margin_sell_cost,
            }


我的疑問是 margin_sell_cost 確定是用收盤價格去算 penalty 齁?           

forced_holded_units 
margin_sell_cost
兩個變數名字是重複的，有一個比較反直覺的事情是 
2號的 [intended_exposure]會有1個forced_holded_units
3號的 [force_holded_exposure] 也會有1個會有1個forced_holded_units 
他們其實是同源的倉，但感覺就出現了兩次。


            response_track_dict[today]["force_holded_exposure"][stock_id] = {
                "forced_holded_units": forced_holded_unit,
                "capital_gain": capital_gain_for_forced_hold,
                "margin_sell_cost": margin_sell_cost_for_forced_hold,
            }

capital_gain vs intended_capital_gain 
capital_gain 在算[3號]時，2號過來的留倉，會創造多少收益 
intended_capital_gain 在算[2號]時，當天開的倉會創造多少收益

capital_gain_for_forced_hold的計算: 
由於無論能不能回補，每天的開盤-收盤收益都會算進 intended capital gain。
所以如果留倉到明天，capital_gain_for_forced_hold的計算，並不是直接算整個倉位從開始到結束的收益，
因為每天的開盤-收盤收益都已經被記入intended capital gain了，所以 capital_gain_for_forced_hold 只會列入剩下還沒算到的部分。

#  留倉 開盤沒漲停收益情況             
capital_gain_for_forced_hold = (
      (prev_close - today_open) * forced_holded_unit * 1000 #開盤先處理被強制留倉的 都還沒有買或考慮新的倉位
              
#  留倉 開盤漲停收益計算          capital_gain_for_forced_hold = (
      (prev_close - today_close) * forced_holded_unit * 1000
      


      response_track_dict[today]["intended_exposure"][stock] = {
            #"intended_units": intended_units,                 shortplan裡面的數量
            #"realized_units": realized_units,                     沒有跌停，成功開出的空倉
            #"intended_capital_gain": intended_capital_gain,   不含各種成本，單純看價差算營收: 開盤 - 收盤) * realized_units * 1000
            #"transaction_fee": transaction_fee,              開倉跟補回部位各收一次     
        開倉: transaction_fee = round(today_open * FEE_RATE0.00021 * realized_units * 1000)
        補回: transaction_fee += round(today_close * FEE_RATE * realized_units * 1000)

                #"transaction_tax": transaction_tax,               
                transaction_tax 是賣出的時候會被收一次。 因為這策略是空，所以開部位的時候就會被收一次半價的 transaction_tax: 
              數額是  round(today_open * TAX_RATE 0.0015 * realized_units * 1000)
             round 是四捨"六"入到整數。 五的話要看情況，個位數如果是奇數就會進位 偶數就會捨去.5 
            但如果沒有當日完成補倉，半價優惠就會被收回，變成兩倍 : tax += tax 
                #"forced_hold": forced_hold,         T or F       只要下面的 unit 不是0，forced_hold 就會是 T 
                #"forced_holded_units": holded_position[next_trade_date].get(stock, 0),           不能補倉的時候 holded_position[next_trade_date] = 今天的realized_unit
                #"margin_sell_cost": margin_sell_cost, round(收盤價格 * PENALTY 0.07 * forced_holded_unit * 1000)


                capital_gain_for_forced_hold的計算: 
由於無論能不能回補，每天的開盤-收盤收益都會算進 intended capital gain。
所以如果留倉到明天，capital_gain_for_forced_hold的計算，並不是直接算整個倉位從開始到結束的收益，
因為每天的開盤-收盤收益都已經被記入intended capital gain了，所以 capital_gain_for_forced_hold 只會列入剩下還沒算到的部分。
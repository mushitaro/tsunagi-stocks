import asyncio
from moomoo import OpenSecTradeContext, TrdEnv, TrdSide, OrderType, RET_OK

def test_order_and_check():
    ctx = OpenSecTradeContext(filter_trdmarket=None, host='127.0.0.1', port=11111)
    sim_acc = 1287360
    
    order_kwargs = dict(
        price=10000.0, # 10000 dollars/yen equivalent budget
        qty=1.0,
        code="US.AMD",
        trd_side=TrdSide.BUY,
        order_type=OrderType.NORMAL,
        trd_env=TrdEnv.SIMULATE,
        acc_id=sim_acc,
    )
    print("Placing order...")
    ret, data = ctx.place_order(**order_kwargs)
    
    if ret != RET_OK:
        print(f"Order failed: {data}")
        return
        
    order_id = data.iloc[0]['order_id']
    print(f"Order placed. ID: {order_id}")
    
    import time
    print("Waiting 3 seconds for execution...")
    time.sleep(3)
    
    print("Fetching order details...")
    ret, order_list = ctx.order_list_query(order_id=order_id, trd_env=TrdEnv.SIMULATE, acc_id=sim_acc)
    if ret == RET_OK and not order_list.empty:
        row = order_list.iloc[0]
        print(f"Status: {row['order_status']}")
        print(f"Filled Qty: {row['dealt_qty']}")
        print(f"Filled Avg Price: {row['dealt_avg_price']}")
        print(f"Total Amount Paid: {row['dealt_qty'] * row['dealt_avg_price']}")
    else:
        print(f"Failed to fetch order: {order_list}")

if __name__ == "__main__":
    test_order_and_check()

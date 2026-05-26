import asyncio
from moomoo import OpenSecTradeContext, TrdEnv, TrdSide, OrderType, RET_OK, SubAccType, SecurityFirm
import sys

def test_order():
    ctx = OpenSecTradeContext(filter_trdmarket=None, host='127.0.0.1', port=11111)
    
    sim_acc = 1287360

    order_kwargs = dict(
        price=10000.0,
        qty=1.0,
        code="US.AMD",
        trd_side=TrdSide.BUY,
        order_type=OrderType.NORMAL,
        trd_env=TrdEnv.SIMULATE,
        acc_id=sim_acc,
        adjust_limit=0.005,
        jp_acc_type=SubAccType.JP_TOKUTEI,
    )
    
    print("Sending order with params:")
    for k, v in order_kwargs.items():
        print(f"  {k} = {v}")
        
    ret, data = ctx.place_order(**order_kwargs)
    
    if ret == RET_OK:
        print("\nOrder Success!")
        print(data)
    else:
        print("\nOrder Failed!")
        print(f"Error Code: {ret}")
        print(f"Error Msg: {data}")
        
    ctx.close()

if __name__ == "__main__":
    test_order()

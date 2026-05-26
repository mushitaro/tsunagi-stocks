import asyncio
from tsunagi.engine.order_router import OrderRouter, OrderRequest
from tsunagi.db.models import Portfolio, StockConfig

async def test_zero_qty_order():
    router = OrderRouter()
    
    req = OrderRequest(
        local_order_id="test-123",
        stock_config_id=1,
        code="US.AMD",
        side="BUY",
        qty=1.0,
        price_at_decision_usd=10000.0,
        trd_env="SIMULATE",
        acc_id="1287360",
        security_firm=None,
        jp_acc_type="JP_TOKUTEI",
        trigger_reason="INITIAL",
    )
    
    result = await router._submit(req)
    print(f"\nOrder Result:")
    print(f"  success: {result.success}")
    print(f"  error: {result.error}")
    print(f"  moomoo_order_id: {result.moomoo_order_id}")
    
    if result.success and result.moomoo_order_id:
        import time
        from tsunagi.moomoo_client.connection import get_context_manager
        print("Waiting 3 seconds for execution...")
        time.sleep(3)
        ctx = get_context_manager().get_trade_ctx("SIMULATE", None)
        from moomoo import TrdEnv
        ret, order_list = ctx.order_list_query(order_id=result.moomoo_order_id, trd_env=TrdEnv.SIMULATE, acc_id=int(req.acc_id))
        if ret == 0 and not order_list.empty:
            row = order_list.iloc[0]
            print(f"\n--- Order Details from Broker ---")
            print(f"Status: {row['order_status']}")
            print(f"Filled Qty: {row['dealt_qty']}")
            print(f"Filled Avg Price: {row['dealt_avg_price']}")
            print(f"Total Amount Paid: {row['dealt_qty'] * row['dealt_avg_price']}")
        else:
            print(f"Failed to fetch order: {order_list}")

if __name__ == "__main__":
    asyncio.run(test_zero_qty_order())

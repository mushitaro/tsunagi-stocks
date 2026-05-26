import asyncio
from tsunagi.moomoo_client.connection import get_context_manager
from moomoo import TrdEnv
from tsunagi.db.session import session_scope
from tsunagi.db.models import Portfolio
from sqlalchemy import select

async def check_mrvl_position():
    async with session_scope() as session:
        result = await session.execute(select(Portfolio).filter_by(trd_env='REAL'))
        pf = result.scalars().first()
    
    ctx = get_context_manager().get_trade_ctx("REAL", None)
    ret, data = ctx.position_list_query(code="US.MRVL", trd_env=TrdEnv.REAL, acc_id=int(pf.acc_id))
    print(ret)
    if ret == 0 and not data.empty:
        print(data[['code', 'qty', 'can_sell_qty']])
    elif ret == 0:
        print("No position found for US.MRVL")

if __name__ == "__main__":
    asyncio.run(check_mrvl_position())

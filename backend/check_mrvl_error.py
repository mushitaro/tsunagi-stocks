import asyncio
from tsunagi.db.session import session_scope
from tsunagi.db.models import TradeState, StockConfig, Portfolio, OrderRecord
from sqlalchemy import select

async def check_mrvl():
    async with session_scope() as session:
        result = await session.execute(select(Portfolio).filter_by(trd_env='REAL'))
        pf = result.scalars().first()
        result = await session.execute(select(StockConfig).filter_by(portfolio_id=pf.id, code='US.MRVL'))
        sc = result.scalars().first()
        if not sc:
            print("MRVL not found in REAL portfolio")
            return
        result = await session.execute(select(TradeState).filter_by(stock_config_id=sc.id))
        ts = result.scalars().first()
        print('State:', ts.state)
        result = await session.execute(select(OrderRecord).filter_by(stock_config_id=sc.id, side='BUY').order_by(OrderRecord.id.desc()).limit(3))
        th = result.scalars().all()
        print('\nBUY History:')
        for h in th:
            print(f"[{h.created_at}] Side: {h.side}, Status: {h.status}, Error: {h.failure_reason}")

if __name__ == "__main__":
    asyncio.run(check_mrvl())

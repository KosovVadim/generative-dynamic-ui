import secrets
import time
from contextlib import asynccontextmanager

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine

from .domain import Problem
from .tables import actions, chats, memory, messages, profiles

COLLECTIONS = {"actions": actions, "chats": chats, "memory": memory}


class Database:
    def __init__(self, url):
        self.engine = create_async_engine(url, pool_pre_ping=True, hide_parameters=True)
        if self.engine.dialect.name == "sqlite":

            @sa.event.listens_for(self.engine.sync_engine, "connect")
            def foreign_keys(connection, _):
                connection.execute("PRAGMA foreign_keys=ON")

    async def register(self, owner, expires):
        async with self.engine.begin() as conn:
            await conn.execute(profiles.insert().values(id=owner, expires=expires))

    async def valid(self, owner):
        async with self.engine.connect() as conn:
            return bool(
                await conn.scalar(
                    sa.select(profiles.c.id).where(
                        profiles.c.id == owner, profiles.c.expires > time.time_ns() // 10**9
                    )
                )
            )

    @asynccontextmanager
    async def transaction(self, owner, write=False):
        async with self.engine.begin() as conn:
            # Serialize only short operations for the same profile. No HTTP inside.
            if write and self.engine.dialect.name == "sqlite":
                await conn.exec_driver_sql("BEGIN IMMEDIATE")
            now = int(time.time())
            query = sa.select(profiles.c.id).where(profiles.c.id == owner, profiles.c.expires > now)
            if write:
                query = query.with_for_update()
            elif self.engine.dialect.name == "postgresql":
                query = query.with_for_update(read=True)
            if not await conn.scalar(query):
                raise Problem("session_expired", 401)
            if write:
                await conn.execute(
                    actions.delete().where(actions.c.owner == owner, actions.c.expires <= now)
                )
            yield SqlRepository(conn, owner)


class SqlRepository:
    def __init__(self, conn, owner):
        self.conn = conn
        self.owner = owner

    def scope(self, table, key):
        return sa.and_(table.c.owner == self.owner, table.c.id == key)

    async def get(self, collection, key):
        table = COLLECTIONS[collection]
        row = (
            (await self.conn.execute(sa.select(table).where(self.scope(table, key))))
            .mappings()
            .first()
        )
        if row is None:
            raise Problem("not_found", 404)
        return {k: v for k, v in row.items() if k != "owner"}

    async def list(self, collection):
        table = COLLECTIONS[collection]
        fields = [c for c in table.c if c.name not in ("owner", "canvas")]
        order = table.c.updated.desc() if table is chats else table.c.id
        query = sa.select(*fields).where(table.c.owner == self.owner)
        if table is actions:
            query = query.where(actions.c.status == "pending", actions.c.expires > int(time.time()))
        rows = await self.conn.execute(query.order_by(order))
        return [dict(row) for row in rows.mappings()]

    async def add(self, collection, data):
        await self.conn.execute(COLLECTIONS[collection].insert().values(owner=self.owner, **data))

    async def change(self, collection, key, data):
        table = COLLECTIONS[collection]
        await self.conn.execute(table.update().where(self.scope(table, key)).values(**data))

    async def remove(self, collection, key):
        table = COLLECTIONS[collection]
        await self.conn.execute(table.delete().where(self.scope(table, key)))
        await self.conn.execute(
            actions.delete().where(
                actions.c.owner == self.owner,
                actions.c.target == key,
                actions.c.status == "pending",
            )
        )

    def turns(self, chat):
        return sa.select(messages.c.content).join(chats).where(self.scope(chats, chat))

    async def history(self, chat, limit=None):
        query = self.turns(chat).order_by(messages.c.revision.desc())
        if limit:
            query = query.limit(limit)
        return list(reversed((await self.conn.scalars(query)).all()))

    async def has_request(self, chat, request_id):
        return (
            await self.conn.scalar(self.turns(chat).where(messages.c.request_id == request_id))
            is not None
        )

    async def append(self, chat, revision, content):
        await self.conn.execute(
            messages.insert().values(
                id=secrets.token_hex(16),
                chat_id=chat,
                revision=revision,
                request_id=content["request_id"],
                content=content,
            )
        )

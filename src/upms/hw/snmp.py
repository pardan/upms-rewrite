from __future__ import annotations

import asyncio
from typing import Any, Protocol

from pysnmp.hlapi.v3arch.asyncio import (
    CommunityData,
    ContextData,
    ObjectIdentity,
    ObjectType,
    SnmpEngine,
    UdpTransportTarget,
    get_cmd,
    walk_cmd,
)
from pysnmp.proto.rfc1902 import OctetString

from upms.drivers.base import DeviceTimeoutError, DriverError

SnmpValue = int | str
MAX_ROWS = 64


class SnmpSource(Protocol):
    def walk(self, oid: str) -> list[SnmpValue]: ...


class PysnmpSource:
    def __init__(self, host: str, community: str, timeout_s: float = 2.0, retries: int = 1) -> None:
        self._host = host
        self._community = community
        self._timeout_s = timeout_s
        self._retries = retries

    def walk(self, oid: str) -> list[SnmpValue]:
        return asyncio.run(self._walk(oid))

    async def _walk(self, oid: str) -> list[SnmpValue]:
        engine = SnmpEngine()
        try:
            target = await UdpTransportTarget.create(
                (self._host, 161), timeout=self._timeout_s, retries=self._retries
            )
            values = await self._walk_subtree(engine, target, oid)
            # Like net-snmp snmpwalk: an empty subtree falls back to a GET of the OID itself.
            return values or await self._get(engine, target, oid)
        finally:
            engine.close_dispatcher()

    async def _get(self, engine: SnmpEngine, target: Any, oid: str) -> list[SnmpValue]:
        error, status, _index, var_binds = await get_cmd(
            engine,
            CommunityData(self._community, mpModel=1),
            target,
            ContextData(),
            ObjectType(ObjectIdentity(oid)),
            lookupMib=False,
        )
        if error:
            raise DeviceTimeoutError(f"{oid}: {error}")
        if status:
            return []
        return [v for v in (_value(value) for _name, value in var_binds) if v is not None]

    async def _walk_subtree(self, engine: SnmpEngine, target: Any, oid: str) -> list[SnmpValue]:
        values: list[SnmpValue | None] = []
        async for error, status, _index, var_binds in walk_cmd(
            engine,
            CommunityData(self._community, mpModel=1),
            target,
            ContextData(),
            ObjectType(ObjectIdentity(oid)),
            lexicographicMode=False,
            lookupMib=False,
            maxRows=MAX_ROWS,
        ):
            if error:
                raise DeviceTimeoutError(f"{oid}: {error}")
            if status:
                raise DriverError(f"{oid}: {status.prettyPrint()}")
            values.extend(_value(value) for _name, value in var_binds)
        return [value for value in values if value is not None]


def _value(value: Any) -> SnmpValue | None:
    if isinstance(value, OctetString):
        return str(value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return None

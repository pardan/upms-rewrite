from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import httpx

DEFAULT_BASE_URL = "http://192.168.8.1"
REBOOT_REQUEST = '<?xml version="1.0" encoding="UTF-8"?><request><Control>1</Control></request>'

# CurrentNetworkType codes as mapped in legacy upms_modem.c huawei_convert_network_type.
NETWORK_TYPES = {
    "0": "No Service",
    "1": "GSM",
    "2": "GPRS (2.5G)",
    "3": "EDGE (2.75G)",
    "4": "WCDMA (3G)",
    "5": "HSDPA (3G)",
    "6": "HSUPA (3G)",
    "7": "HSPA (3G)",
    "8": "TD-SCDMA (3G)",
    "9": "HSPA+ (4G)",
    "10": "EV-DO rev. 0",
    "11": "EV-DO rev. A",
    "12": "EV-DO rev. B",
    "13": "1xRTT",
    "14": "UMB",
    "15": "1xEVDV",
    "16": "3xRTT",
    "17": "HSPA+ 64QAM",
    "18": "HSPA+ MIMO",
    "19": "LTE (4G)",
    "41": "UMTS (3G)",
    "44": "HSPA (3G)",
    "45": "HSPA+ (3G)",
    "46": "DC-HSPA+ (3G)",
    "64": "HSPA (3G)",
    "65": "HSPA+ (3G)",
    "101": "LTE (4G)",
}

NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


class ModemError(Exception):
    pass


@dataclass(frozen=True)
class ModemInfo:
    operator: str | None
    network_type: str | None
    signal_bar: int | None
    rssi_dbm: int | None
    rsrp_dbm: int | None
    rsrq_db: float | None
    sinr_db: float | None
    month_upload_bytes: int | None
    month_download_bytes: int | None

    @property
    def month_data_used_bytes(self) -> int | None:
        if self.month_upload_bytes is None or self.month_download_bytes is None:
            return None
        return self.month_upload_bytes + self.month_download_bytes


class HiLinkModem:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout_s: float = 5.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(base_url=base_url, timeout=timeout_s, transport=transport)

    def __enter__(self) -> HiLinkModem:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def read_info(self) -> ModemInfo:
        status = self._get("/api/monitoring/status")
        signal = self._get("/api/device/signal")
        month = self._get("/api/monitoring/month_statistics")
        plmn = self._get("/api/net/current-plmn")
        network_code = _text(status, "CurrentNetworkType")
        return ModemInfo(
            operator=_text(plmn, "ShortName") or _text(plmn, "FullName"),
            network_type=NETWORK_TYPES.get(network_code or ""),
            signal_bar=_int(status, "SignalIcon"),
            rssi_dbm=_int(signal, "rssi"),
            rsrp_dbm=_int(signal, "rsrp"),
            rsrq_db=_float(signal, "rsrq"),
            sinr_db=_float(signal, "sinr"),
            month_upload_bytes=_int(month, "CurrentMonthUpload"),
            month_download_bytes=_int(month, "CurrentMonthDownload"),
        )

    def reboot(self) -> None:
        self._post("/api/device/control", REBOOT_REQUEST)

    def _session(self) -> dict[str, str]:
        tokens = self._request("GET", "/api/webserver/SesTokInfo", {})
        cookie = _text(tokens, "SesInfo")
        token = _text(tokens, "TokInfo")
        if not cookie or not token:
            raise ModemError("SesTokInfo without session or token")
        return {"Cookie": cookie, "__RequestVerificationToken": token}

    def _get(self, path: str) -> ET.Element:
        return self._request("GET", path, self._session())

    def _post(self, path: str, body: str) -> ET.Element:
        headers = {**self._session(), "Content-Type": "application/xml"}
        response = self._request("POST", path, headers, body)
        if response.tag != "response" or (response.text or "").strip() != "OK":
            raise ModemError(f"{path} did not return OK")
        return response

    def _request(
        self, method: str, path: str, headers: dict[str, str], body: str | None = None
    ) -> ET.Element:
        try:
            response = self._http.request(method, path, headers=headers, content=body)
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise ModemError(f"{method} {path}: {error}") from error
        try:
            root = ET.fromstring(response.content)
        except ET.ParseError as error:
            raise ModemError(f"{path}: invalid XML") from error
        if root.tag == "error":
            raise ModemError(f"{path}: error code {_text(root, 'code')}")
        return root


def _text(root: ET.Element, tag: str) -> str | None:
    value = root.findtext(tag)
    return value.strip() if value and value.strip() else None


def _number(root: ET.Element, tag: str) -> str | None:
    text = _text(root, tag)
    match = NUMBER.search(text) if text else None
    return match.group() if match else None


def _int(root: ET.Element, tag: str) -> int | None:
    number = _number(root, tag)
    return int(float(number)) if number is not None else None


def _float(root: ET.Element, tag: str) -> float | None:
    number = _number(root, tag)
    return float(number) if number is not None else None

import httpx
import pytest

from upms.hw.modem import HiLinkModem, ModemError, ModemInfo

SESSION = "<response><SesInfo>SessionID=abc</SesInfo><TokInfo>tok-{n}</TokInfo></response>"
RESPONSES = {
    "/api/monitoring/status": (
        "<response><SignalIcon>4</SignalIcon><CurrentNetworkType>19</CurrentNetworkType></response>"
    ),
    "/api/device/signal": (
        "<response><rssi>&gt;=-51dBm</rssi><rsrp>-95dBm</rsrp><rsrq>-11.0dB</rsrq>"
        "<sinr>8dB</sinr></response>"
    ),
    "/api/monitoring/month_statistics": (
        "<response><CurrentMonthDownload>1500</CurrentMonthDownload>"
        "<CurrentMonthUpload>500</CurrentMonthUpload></response>"
    ),
    "/api/net/current-plmn": (
        "<response><FullName>TELKOMSEL</FullName><ShortName>TSEL</ShortName></response>"
    ),
    "/api/device/control": "<response>OK</response>",
}


class FakeModem:
    def __init__(self, overrides: dict[str, str] | None = None) -> None:
        self.responses = {**RESPONSES, **(overrides or {})}
        self.requests: list[httpx.Request] = []
        self.tokens = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/api/webserver/SesTokInfo":
            self.tokens += 1
            return httpx.Response(200, text=SESSION.format(n=self.tokens))
        return httpx.Response(200, text=self.responses[request.url.path])

    def client(self) -> HiLinkModem:
        return HiLinkModem(transport=httpx.MockTransport(self.handle))


def test_read_info_parses_all_fields() -> None:
    with FakeModem().client() as modem:
        info = modem.read_info()

    assert info == ModemInfo(
        operator="TSEL",
        network_type="LTE (4G)",
        signal_bar=4,
        rssi_dbm=-51,
        rsrp_dbm=-95,
        rsrq_db=-11.0,
        sinr_db=8.0,
        month_upload_bytes=500,
        month_download_bytes=1500,
    )
    assert info.month_data_used_bytes == 2000


def test_every_request_carries_session_headers() -> None:
    fake = FakeModem()
    with fake.client() as modem:
        modem.read_info()

    api_calls = [r for r in fake.requests if r.url.path != "/api/webserver/SesTokInfo"]
    assert all(r.headers["Cookie"] == "SessionID=abc" for r in api_calls)
    assert all(r.headers["__RequestVerificationToken"].startswith("tok-") for r in api_calls)


def test_reboot_posts_control_with_fresh_token() -> None:
    fake = FakeModem()
    with fake.client() as modem:
        modem.reboot()

    post = fake.requests[-1]
    assert post.method == "POST"
    assert post.url.path == "/api/device/control"
    assert b"<Control>1</Control>" in post.content
    assert post.headers["__RequestVerificationToken"] == "tok-1"


def test_missing_values_become_none() -> None:
    fake = FakeModem({"/api/device/signal": "<response><rssi></rssi></response>"})
    with fake.client() as modem:
        info = modem.read_info()

    assert info.rssi_dbm is None
    assert info.sinr_db is None


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"/api/device/control": "<error><code>125003</code></error>"}, "error code 125003"),
        ({"/api/device/control": "<response>FAIL</response>"}, "did not return OK"),
        ({"/api/device/control": "not xml"}, "invalid XML"),
    ],
)
def test_reboot_errors(overrides: dict[str, str], message: str) -> None:
    with FakeModem(overrides).client() as modem, pytest.raises(ModemError, match=message):
        modem.reboot()


def test_network_failure_is_modem_error() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    with (
        HiLinkModem(transport=httpx.MockTransport(refuse)) as modem,
        pytest.raises(ModemError, match="timed out"),
    ):
        modem.read_info()

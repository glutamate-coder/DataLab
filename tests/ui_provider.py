"""End-to-end onboarding with two loopback model endpoints and an in-memory key store."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from .ui_smoke import main


def scenario(page, bridge, tmp, shot):
    vault = {}
    seen = []
    state = bridge._cfg
    state.v.update(enabled=False, model="", scope="summary")
    state.window = None
    bridge._agent.ask = lambda *args: (_ for _ in ()).throw(AssertionError("unexpected chat"))

    class Endpoint(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            auth = self.headers.get("Authorization")
            seen.append((self.path, auth))
            if auth == "Bearer rejected-on-purpose":
                self.send_response(401)
                data = {"message": "rejected-on-purpose"}
            else:
                self.send_response(200)
                data = {"id": "demo", "context_length": 65536}
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

    page.set_viewport_size({"width": 1200, "height": 720})
    page.set_default_timeout(9500)
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server,
        patch("lab.agent._credential", side_effect=vault.get),
        patch("lab.agent._write_credential", side_effect=lambda k, v: vault.__setitem__(k, v)),
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            address = f"http://127.0.0.1:{server.server_port}"
            page.reload()
            page.locator(".homeFoot").wait_for()
            assert "免费开源" not in page.locator(".home").inner_text()
            assert "费用" in page.locator(".homeFoot").inner_text()
            assert page.get_by_role("button", name="配置模型", exact=True).count() == 1
            shot("provider-home")
            page.locator("header").get_by_title("设置", exact=True).click()
            modal = page.get_by_role("dialog")
            check = modal.get_by_role("button", name="检查接口")
            url = modal.get_by_label("API 地址")
            model = modal.get_by_label("模型名称")
            key = modal.get_by_label("API 密钥", exact=True)
            modal.get_by_text("仅发结构和统计摘要", exact=False).first.wait_for()
            modal.get_by_text("最多 8 行样例", exact=False).first.wait_for()
            assert "免费开源" not in modal.inner_text() and "费用" in modal.inner_text()
            assert not modal.get_by_label("允许发送的表格记录范围").count()
            assert not modal.locator('option[value="sample"], option[value="full"]').count()
            docs = modal.get_by_label("按需共享资料文件名和相关文字")
            # Opening settings dismisses the guide. Provider checks must leave that file alone.
            before_check = state.path.read_bytes()
            assert json.loads(before_check) == {"onboarding_seen": True}
            url.fill(address + "/one/v1")
            model.fill("demo")
            key.fill("rejected-on-purpose")
            check.click()
            modal.locator(".warning").wait_for()
            assert "rejected-on-purpose" not in modal.inner_text()
            key.fill("first-vault-entry")
            check.click()
            modal.get_by_text("65,536 tokens", exact=False).last.wait_for()
            assert len(seen) == 2 and not vault and state.path.read_bytes() == before_check
            assert not state.v["enabled"]
            shot("provider-check")
            modal.get_by_label("启用 OpenAI 兼容接口").check()
            docs.check()
            prompts = modal.get_by_role("button", name="系统提示词", exact=True)
            prompts.click()
            assert "敏感数据" in modal.inner_text()
            assert all(not field.input_value() for field in modal.locator("textarea").all())
            shot("provider-prompts-empty")
            for name, value in (
                ("通用偏好", "多用对照图"),
                ("探索数据", "比较同期"),
                ("生成方案", "说明单位"),
                ("修改方案", "保持图表配色"),
            ):
                modal.get_by_label(name, exact=True).fill(value)
            shot("provider-prompts")
            modal.get_by_role("button", name="保存设置").click()
            modal.wait_for(state="hidden")
            assert len(vault) == 1 and state.secret() == "first-vault-entry"
            assert "first-vault-entry" not in state.path.read_text("utf8")
            assert state.v["enabled"] and state.v["scope"] == "summary" and state.v["documents"]
            assert json.loads(state.path.read_text("utf8"))["scope"] == "summary"
            assert state.v["system_prompts"]["explore"] == "比较同期"
            page.locator("header").get_by_title("设置", exact=True).click()
            prompts.click()
            assert modal.get_by_label("修改方案", exact=True).input_value() == "保持图表配色"
            modal.get_by_label("通用偏好", exact=True).fill("不保存")
            modal.get_by_role("button", name="模型与数据", exact=True).click()
            assert "已配置" in key.get_attribute("placeholder")
            assert modal.get_by_role("button", name="测试对话（可能计费）").is_visible()
            key.fill("unsubmitted-new-key")
            url.fill(address + "/two/v1")
            assert key.input_value() == ""
            assert not docs.is_checked()
            assert modal.get_by_text("仅发结构和统计摘要", exact=False).first.is_visible()
            assert not modal.get_by_text("移除此地址的系统凭据", exact=False).count()
            check.click()
            modal.get_by_text("65,536 tokens", exact=False).last.wait_for()
            assert seen[-1] == ("/two/v1/models/demo", None)
            assert state.v["url"].endswith("/one/v1") and state.v["scope"] == "summary"
            assert not modal.get_by_role("button", name="测试对话（可能计费）").count()
            assert all(path.endswith("/models/demo") for path, _ in seen)
            assert modal.get_by_role("button", name="保存设置").bounding_box()["y"] < 685
            result = modal.locator(".providerGrid [role=status]").first.bounding_box()
            assert (
                result["y"] + result["height"]
                <= modal.locator(".providerActions").bounding_box()["y"] + 1
            )
            shot("provider-change")
            modal.get_by_role("button", name="取消", exact=True).click()
            assert state.v["system_prompts"]["common"] == "多用对照图"
            assert state.v["url"].endswith("/one/v1")
            assert all(
                value not in str(state.public())
                for value in ("unsubmitted-new-key", "first-vault-entry")
            )
        finally:
            server.shutdown()
    print("Provider setup, local metadata, failed auth, isolation and cancellation passed")


if __name__ == "__main__":
    main(scenario)

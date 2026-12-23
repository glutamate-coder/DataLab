"""Exercise the Data tab against the desktop bridge and local, disposable inputs."""

import numpy as np
import pandas as pd
import soundfile
from PIL import Image
from scipy.io import savemat

from .ui_smoke import main


def scenario(page, bridge, tmp, shot):
    root = tmp / "设备运行分析"
    root.mkdir()
    bridge._choose = lambda *a, **kw: [str(root)]
    page.set_default_timeout(12000)
    wave = np.sin(np.linspace(0, 60, 12000))
    y, x = np.mgrid[-3:3:32j, -5:5:64j]
    grid = np.exp(-((x - 2) ** 2 + y**2)) + np.exp(-((x + 2) ** 2 + (y - 1) ** 2))
    savemat(root / "sensor.mat", {"signal": wave, "scan": np.stack([grid, grid + 5])})
    soundfile.write(root / "audio.wav", np.stack([wave, wave / 4], axis=1), 8000)
    Image.new("RGB", (200, 120), "teal").save(root / "image.png")
    (root / "notes.txt").write_text("采样开始\n检查声道", encoding="utf8")
    with pd.ExcelWriter(root / "measurements.xlsx") as book:
        for name in ("A", "B"):
            pd.DataFrame({name: [1, 2, 3]}).to_excel(book, sheet_name=name, index=False)
    page.get_by_text("打开已有文件夹", exact=True).click()
    page.locator('.files button[title="sensor.mat"]').click()
    tab = page.locator("main")
    tab.locator(".sourceWave").wait_for()
    assert not tab.locator(".tableWrap").count()
    tab.locator(".sourceWave").hover(position={"x": 1, "y": 2})
    tab.get_by_text("索引 0 – 17", exact=True).wait_for()
    shot("preview-signal")
    tab.get_by_label("所选变量或数据集").select_option("scan")
    tab.locator(".sourceMatrix").wait_for()
    tab.locator(".sourcePreview input").fill("1")
    tab.get_by_text("查看切片", exact=True).click()
    tab.locator(".sourcePreview").get_by_text("5.9956", exact=False).wait_for()
    tab.locator(".sourceMatrix").hover(position={"x": 2, "y": 2})
    tab.get_by_text("[1, 0, 0] =", exact=False).wait_for()
    shot("preview-slice")
    selector = tab.get_by_label("预览文件")
    selector.select_option("audio.wav")
    tab.locator(".sourceWave").wait_for()
    tab.get_by_label("声道", exact=True).select_option("1")
    tab.get_by_text("范围 -0.25", exact=False).wait_for()
    selector.select_option("image.png")
    tab.locator(".sourcePreview img").wait_for()
    assert tab.locator(".sourcePreview img").evaluate("el => el.naturalWidth === 200")
    selector.select_option("notes.txt")
    tab.locator(".sourceText").filter(has_text="检查声道").wait_for()
    selector.select_option("measurements.xlsx")
    tab.get_by_label("工作表或数据集").select_option("B")
    tab.locator(".tableWrap th").get_by_text("B", exact=True).first.click()
    tab.get_by_text("引用字段", exact=True).wait_for()
    assert not tab.locator(".sourcePreview").count()


if __name__ == "__main__":
    main(scenario)

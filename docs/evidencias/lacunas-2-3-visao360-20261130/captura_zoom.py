from pathlib import Path
from playwright.sync_api import sync_playwright

SAIDA = Path(__file__).resolve().parent

with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1920, "height": 1400})
    page.goto("http://localhost:8599", wait_until="networkidle")
    page.wait_for_selector(".v360-ticker", timeout=60000)
    page.wait_for_timeout(1200)

    # Localiza o texto "CRESCIMENTO" e tira screenshot da região ao redor
    loc = page.get_by_text("2 de 2 indicadores disponíveis", exact=False).first
    loc.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=str(SAIDA / "zoom-crescimento.png"), clip={
        "x": 0, "y": max(0, loc.bounding_box()["y"] - 350), "width": 1920, "height": 650,
    })

    loc2 = page.get_by_text("Potencial das referências", exact=False).first
    loc2.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=str(SAIDA / "zoom-potencial-referencias.png"), clip={
        "x": 0, "y": max(0, loc2.bounding_box()["y"] - 400), "width": 1920, "height": 650,
    })
    b.close()
print("ok")

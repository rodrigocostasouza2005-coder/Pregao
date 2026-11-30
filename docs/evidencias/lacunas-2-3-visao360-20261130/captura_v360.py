# Captura Playwright REAL (navegador de verdade, JS/layout executados) da
# Visão 360 pra validar os itens 2 e 3 do backlog
# docs/lacunas-visao-360-20261126.md (missão de 2026-11-30):
#
# - item 2: categoria "Crescimento" preenchida via fallback pro yfinance
#   (receita_yoy_pct/lucro_yoy_pct) quando o Comitê não tem a série
#   trimestral da CVM, com rótulo de origem explícito ("yfinance").
# - item 3: potencial do P/L setorial e do consenso (upside_pl_setorial_pct/
#   upside_consenso_pct) vindo do consolidado, sem overflow/vazamento
#   técnico na nota de "Potencial das referências".
#
# Mesmo mecanismo dos harnesses anteriores (ver docs/evidencias/
# visao-360-redesign-20261126/captura_v360.py): mede scrollWidth do body/html
# (overflow horizontal = reprovação) e elementos fora do viewport, e tira
# screenshot de página inteira pra inspeção visual.
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8599"
SAIDA = Path(__file__).resolve().parent

_JS_MEDIDAS = """() => {
  const vw = window.innerWidth;
  const estourando = [...document.querySelectorAll('body *')]
    .filter(el => {
      const r = el.getBoundingClientRect();
      return r.width > 0 && (r.right > vw + 2 || r.left < -2);
    })
    .slice(0, 12)
    .map(el => ({
      tag: el.tagName.toLowerCase(),
      cls: (el.className || '').toString().slice(0, 90),
      left: Math.round(el.getBoundingClientRect().left),
      right: Math.round(el.getBoundingClientRect().right),
    }));
  return {
    innerWidth: vw,
    bodyScrollWidth: document.body.scrollWidth,
    htmlScrollWidth: document.documentElement.scrollWidth,
    alturaTotal: document.documentElement.scrollHeight,
    elementosEstourando: estourando,
  };
}"""


def _esperar_render(pagina):
    pagina.wait_for_selector(".v360-ticker", timeout=60_000)
    pagina.wait_for_timeout(1200)


def main():
    relatorio = {}
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        pagina = navegador.new_page(viewport={"width": 1920, "height": 1400})
        pagina.goto(BASE, wait_until="networkidle")
        _esperar_render(pagina)

        # innerText reflete o text-transform:uppercase CSS dos rótulos
        # (ex: "RECEITA LÍQUIDA YoY" vira "RECEITA LÍQUIDA YOY" no texto
        # extraído) - comparação em minúsculas evita falso-negativo por
        # isso, sem perder a checagem de conteúdo real.
        texto = pagina.inner_text("body")
        texto_min = texto.lower()
        relatorio["medidas"] = pagina.evaluate(_JS_MEDIDAS)
        pagina.screenshot(path=str(SAIDA / "desktop-1920-completa.png"), full_page=True)

        # Checagens de conteúdo (item 2 e item 3), direto no texto renderizado
        # pelo NAVEGADOR (não pelo AppTest - já cobertos em
        # tests/test_visao_360_tab.py; aqui o que importa é o LAYOUT real).
        checagens = {
            "item2_categoria_crescimento_presente": "crescimento" in texto_min,
            "item2_receita_yoy_fallback_rotulado_yfinance": (
                "yfinance" in texto_min and "receita líquida yoy" in texto_min
            ),
            "item2_lucro_yoy_presente": "lucro yoy" in texto_min,
            "item2_valor_receita_yoy_32_4": "32,40" in texto,
            "item2_valor_lucro_yoy_21_5": "21,50" in texto,
            "item3_potencial_pl_setorial_presente": "p/l do setor" in texto_min and "14,8" in texto,
            "item3_potencial_consenso_presente": "consenso das casas" in texto_min and "20,7" in texto,
            "item3_nota_calculado_na_consolidacao": "calculado na consolidação" in texto_min,
        }
        relatorio["checagens"] = checagens
        pagina.close()
        navegador.close()

    (SAIDA / "medidas.json").write_text(json.dumps(relatorio, indent=2, ensure_ascii=False),
                                        encoding="utf-8")
    print(json.dumps(relatorio, indent=2, ensure_ascii=False))

    falhas = []
    medidas = relatorio["medidas"]
    vw = medidas["innerWidth"]
    if medidas["bodyScrollWidth"] > vw + 2 or medidas["htmlScrollWidth"] > vw + 2:
        falhas.append(
            f"overflow horizontal (body={medidas['bodyScrollWidth']}, "
            f"html={medidas['htmlScrollWidth']}, viewport={vw})"
        )
    if medidas["elementosEstourando"]:
        falhas.append(f"{len(medidas['elementosEstourando'])} elemento(s) fora do viewport -> "
                      f"{medidas['elementosEstourando'][:3]}")
    for nome, ok in checagens.items():
        if not ok:
            falhas.append(f"checagem de conteúdo falhou: {nome}")

    if falhas:
        print("\n=== REPROVADO ===")
        for f in falhas:
            print(" -", f)
        sys.exit(1)
    print("\n=== OK: itens 2 e 3 renderizam corretamente, sem overflow horizontal ===")


if __name__ == "__main__":
    main()

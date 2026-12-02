# Auditoria X Radar — drift-check (2026-12-01)

Checagem de deriva (Frente G, missão de auditoria paralela). Não reaudita
a arquitetura — isso já está em
`docs/x-radar-inteligencia-social-20261030.md` (PR #202) e é conhecido.
Objetivo único: confirmar que nada mudou desde 2026-10-30 e que nenhuma
chamada real/custo está sendo gerado sem aprovação.

## Resultado: sem mudança desde 30/10, reconfirmado

- **Nenhum commit de conteúdo** em `data/x_radar/*`, `data/x_signals.py`
  ou `sql/x_radar.sql` desde `e181e04` (30/10, feature original). O único
  commit que tocou o pacote depois disso foi `26757b7` (#355, 24/11), e
  só trocou 2 blocos `except Exception` em `data/x_radar/cruzamento.py`
  por `except Exception as exc` com log — comportamento idêntico, sem
  tocar credencial/conector/custo.
- **`X_BEARER_TOKEN` continua ausente** em todos os lugares verificados:
  sem variável de ambiente no shell, sem `.streamlit/secrets.toml` real
  (só existe `secrets.toml.example`), sem `.env` com o token. Nenhum
  workflow em `.github/workflows/*` referencia `X_BEARER_TOKEN` ou
  `x_bearer`.
- **`config.obter_credencial_x()`** (`config.py:661-680`) continua
  retornando `None` sem token — nunca string vazia, nunca presume.
- **`data/x_signals.py:status_credencial()`** continua sem fazer nenhuma
  chamada de rede quando não há token (`if not token: return
  {"estado": "sem_credencial", ...}` antes de qualquer `requests.get`).
  Só chamaria a API (1 requisição mínima) se um token existisse — que
  não é o caso.
- **`jobs/coordenador.py`** chama `executar_ciclo_radar_x()` a cada
  ciclo (função 3 do job agendado), mas `data/x_radar/__init__.py:
  executar_ciclo()` verifica a credencial primeiro e retorna
  `ok=False` com o motivo exato sem tentar coletar — mesmo padrão já
  documentado em 30/10, sem alteração.
- Nenhum arquivo novo, nenhuma mudança não commitada, nenhum teste novo
  fora dos 14 já existentes em `tests/test_x_signals.py` +
  `tests/test_x_radar_*.py` (classificador/conector/coordenador/
  cruzamento/relevancia/store/tab_ui) e `tests/fixtures/x_radar_posts.py`.

## Conclusão

Estado idêntico ao registrado em `docs/x-radar-inteligencia-social-20261030.md`:
conector pronto e desligado, zero custo sendo gerado, decisão de produto
(orçamento não aprovado) ainda em vigor. Nenhum achado novo nesta
checagem — é reconfirmação, não auditoria nova.

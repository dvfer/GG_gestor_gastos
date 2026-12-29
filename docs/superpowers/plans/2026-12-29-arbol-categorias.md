# Árbol de categorías nuevo — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que "Traspaso propio" y "Préstamos" no cuenten como gasto, y migrar reglas, movimientos y presupuestos de producción al árbol nuevo.

**Architecture:** Hay una constante de categorías que no son gasto, y su predicado SQL se aplica en las consultas de gasto de `db/__init__.py`. La proyección de cuotas queda fuera de ese cambio. `list_movements` expone `not_spending` para que el frontend sume igual. La migración es un script descartable que habla con la API HTTP de producción.

**Tech Stack:** Python 3 / FastAPI / SQLite, HTML+JS sin framework, pytest.

**Spec:** `docs/superpowers/specs/2026-12-28-arbol-categorias-design.md`

## Global Constraints

- Categorías que no son gasto: exactamente `Traspaso propio` y `Préstamos`, con comparación COLLATE NOCASE.
- La proyección de cuotas (`installment_projection`) sigue filtrando solo por `m.excluded`.
- Producción: `https://sverva.tailce3295.ts.net:8445`, sin auth. Para curl usar `rtk proxy curl`, porque el wrapper de rtk altera el JSON.
- Deploy: el agente hace commit, push y `ssh sverva 'cd ~/gg && git pull'`. El rebuild lo corre el usuario: `ssh -t sverva 'cd ~/gg && sudo docker compose up -d --build'`.
- La migración **no** se aplica sin que el usuario haya respondido la tanda de casos dudosos.

## Review Focus

- Un movimiento que es Préstamos **por regla** (sin categoría manual) también tiene que quedar fuera del gasto → test en Task 1.
- Una categoría escrita a mano en minúsculas desde Telegram ("préstamos") tiene que quedar fuera → test en Task 1. Ojo: NOCASE de SQLite solo pliega ASCII, así que "PRÉSTAMOS" no coincide. Se acepta.
- Un movimiento que es Préstamos y además tiene `excluded=1` no cuenta, y tampoco aparece en cuotas → cubierto por la lógica existente, sin test nuevo.
- Un presupuesto que se ponga sobre Préstamos tiene que mostrar 0 gastado → cubierto por el assert de `budget_status` en Task 1.
- Tras migrar, ninguna regla ni movimiento debería seguir con las categorías viejas (Pasaje, Delivery, Comida sin sub, Papas, Papás, Transferencia) → verificación en Task 4.

---

### Task 1: Backend — categorías que no son gasto

**Files:**
- Modify: `db/__init__.py` (constantes cerca de las líneas 12-24; `list_movements` cerca de la 100; `budget_status` cerca de la 254; `spending` cerca de la 297; `monthly_by_category` cerca de la 312)
- Test: `db/test_db.py`

**Interfaces:**
- Produces: `db.NOT_SPENDING: tuple[str, ...] = ("Traspaso propio", "Préstamos")`. Una cadena `_COUNTS_SQL` con el predicado "cuenta como gasto" (`NOT m.excluded AND NOT (<categoría efectiva> COLLATE NOCASE IN NOT_SPENDING)`), que requiere `_FROM_SQL`. `list_movements` agrega en cada fila `not_spending: int` (0 o 1).

- [ ] **Step 1: Escribir el test que falla** `test_not_spending_categories(tmp_path, monkeypatch)`:

```python
monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
db.init_db()
today = date.today()
when = today.strftime("%d/%m/%Y 12:00")
loan = db.insert_movement(50_000, "****3670", "MAKI SUSHI", when, "s", "b", is_credit=True)
db.insert_movement(7_000, "****7801", "DIEGO VARELA", when, "s", "b")
db.insert_movement(3_000, "****7801", "KIOSKO", when, "s", "b")
db.update_movement(loan, category="Préstamos", subcategory="Papás")
db.upsert_rule("diego varela", "Traspaso propio")         # por regla
db.upsert_rule("kiosko", "Comida", "Fuera")
db.upsert_budget("Préstamos", 10_000)
month = today.strftime("%Y-%m")

assert {r["category"] for r in db.monthly_by_category(1)} == {"Comida"}
assert sum(r["total"] for r in db.spending(today, today)) == 3_000
assert next(b for b in db.budget_status(month) if b["category"] == "Préstamos")["spent"] == 0
assert sum(db.installment_projection(today)[0].values()) == 50_000   # cuotas: sí cuenta
flags = {m["merchant"]: m["not_spending"] for m in db.list_movements(10, 0)}
assert flags == {"MAKI SUSHI": 1, "DIEGO VARELA": 1, "KIOSKO": 0}

db.update_movement(loan, category="préstamos")            # escrito a mano en minúsculas
assert {r["category"] for r in db.monthly_by_category(1)} == {"Comida"}
```

- [ ] **Step 2: Correrlo y verificar que falla**
Run: `python -m pytest db/test_db.py::test_not_spending_categories -v`
Expected: FAIL (KeyError `not_spending` o los totales incluyen Préstamos).

- [ ] **Step 3: Implementar.** Agregar `NOT_SPENDING` y `_COUNTS_SQL`, y reemplazar `NOT m.excluded` por `{_COUNTS_SQL}` en `budget_status`, `spending` y `monthly_by_category`. `spending` pasa a usar `FROM {_FROM_SQL}`. **No tocar** `installment_projection`. En `list_movements`, agregar la columna `NOT (<categoría efectiva> COLLATE NOCASE IN (...)) = 0 AS not_spending`, o una forma equivalente.

- [ ] **Step 4: Correr toda la suite**
Run: `python -m pytest -q`
Expected: todo pasa (44 previos + 1).

- [ ] **Step 5: Commit**
```bash
git add db/__init__.py db/test_db.py
git commit -m "feat: Traspaso propio y Préstamos no cuentan como gasto"
```

### Task 2: Frontend — tratar `not_spending` como excluido al sumar

**Files:**
- Modify: `static/movements.html:103,173`, `static/insights.html:76,200`

**Interfaces:**
- Consumes: el campo `not_spending` de `/expenses` (Task 1).

- [ ] **Step 1:** En las cuatro líneas, el filtro `!m.excluded` pasa a `!m.excluded && !m.not_spending`. En `movements.html:173`, la fila se tacha si `m.excluded || m.not_spending`. El checkbox de la línea 170 sigue ligado solo a `m.excluded`.
- [ ] **Step 2: Verificar.** `node --check` sobre el `<script>` extraído de cada HTML no debe dar error. Con `DB_PATH=/tmp/gg-plan.db uvicorn main:app --port 8099` y un movimiento en Préstamos, `/movements` lo muestra tachado y no lo suma en el total.
- [ ] **Step 3: Commit**
```bash
git add static/movements.html static/insights.html
git commit -m "feat: la UI no suma categorías que no son gasto"
```

### Task 3: Deploy

- [ ] **Step 1:** `git push`, y luego `ssh sverva 'cd ~/gg && git pull'`.
- [ ] **Step 2:** Pedirle al usuario que corra `ssh -t sverva 'cd ~/gg && sudo docker compose up -d --build'`.
- [ ] **Step 3: Verificar** con `rtk proxy curl -s "https://sverva.tailce3295.ts.net:8445/expenses?limit=1"`. La respuesta debe incluir `not_spending`.

### Task 4: Migración de datos (script descartable)

**Files:**
- Create: `/tmp/gg-migra/migra.py`, fuera del repo. Usa `urllib` de la stdlib, y `--apply` aplica (sin esa opción es dry run).

**Interfaces:**
- Consumes: la API de producción (`GET /rules`, `GET /budgets`, `GET /expenses?limit=100000`, `PUT /rules` con `{pattern, category, subcategory, old_pattern?}`, `DELETE /rules/{pattern}`, `PATCH /movements/{id}` con `{category, subcategory, excluded?}`, `PUT /budgets` con `{category, subcategory, amount}`, `DELETE /budgets/{category}?subcategory=`).
- Los movimientos de `/expenses` traen la categoría **efectiva**, sin decir si es manual o por regla. Por eso el script primero reescribe las reglas y después recalcula: un movimiento solo se parchea si, tras cambiar las reglas, su categoría efectiva todavía no es la nueva.

- [ ] **Step 1: Respaldar.** Guardar las tres respuestas GET en `/tmp/gg-migra/backup-<timestamp>.json`.
- [ ] **Step 2: Implementar el mapeo** como una función `target(m: dict) -> tuple[str, str|None, bool|None] | None` (categoría, subcategoría, nuevo `excluded`; `None` si no cambia), con la tabla del spec ("Mapeo de reclasificación" y "Ya revisado en producción"). Las reglas se mapean con la misma tabla aplicada a `{merchant: pattern, category, subcategory}`. Reglas nuevas: `ahorro vivienda` → Ahorro/Inversión › Ahorro. Reglas que se borran: las de Transferencia por persona, salvo Ignacio Pedrero, que pasa a Préstamos › Ignacio. Presupuesto: `Delivery` → `Comida › Delivery` con el mismo monto.
- [ ] **Step 3: Dry run.** Debe imprimir cada cambio (regla, movimiento y presupuesto) y, al final, la **lista de dudosos**: SII, MP *MERCADOPAGO NT, MERCADO PAGO 4 TCOM, Wise Jpm sin categoría, BLUPOINT, FALABELLA, Servipag, Sebastian Jofre, los Uber del 14-11 con `excluded=1`, y lo que quede en Sin categoría sobre 50.000.
- [ ] **Step 4: Tanda de dudosos.** Mostrarle al usuario la lista en un solo mensaje, incorporar sus respuestas al mapeo y repetir el dry run.
- [ ] **Step 5: Aplicar** con `python3 -I /tmp/gg-migra/migra.py --apply`.
- [ ] **Step 6: Verificar.** Pedir de nuevo `/rules` y `/expenses`. Ninguna categoría efectiva puede ser `Pasaje`, `Delivery`, `Papas`, `Papás` o `Transferencia`, y `Comida` no puede quedar sin subcategoría. `/budgets` debe contener `Comida › Delivery 50000`. Mostrarle al usuario el nuevo total por categoría del mes.
- [ ] **Step 7 (opcional, si el usuario lo pide):** regenerar `gg-config.json` y hacer commit.

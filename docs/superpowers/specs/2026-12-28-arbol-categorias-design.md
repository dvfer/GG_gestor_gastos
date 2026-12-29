# Árbol de categorías nuevo y reclasificación (pieza 1 de 3)

## Por qué

El objetivo es ver con claridad a dónde se va la plata. Hoy no se puede, por cuatro razones:

- "Sin categoría" es lo más grande (4,9 M en 132 movimientos, mar–dic 2026), y casi la mitad son traspasos entre cuentas propias (Diego Varela), que no son gasto.
- La comida está repartida en Comida, Delivery, GastoHormiga y Supermercado, que se pisan.
- Las categorías mezclan *cómo* se pagó con *para qué*: Transferencia, o Pasaje, que junta el transporte diario con los viajes.
- Hay plata que sale pero vuelve (préstamos a Ignacio, lo que se paga por los papás) y hoy cuenta como gasto.

Esta es la pieza 1. Después vienen la marca "hormiga" (pieza 2) y los eventos (pieza 3), cada una con su propio diseño.

## Objetivos

1. Que los movimientos en categorías que **no son gasto** no sumen en totales, gráficos, presupuestos ni en el resumen de Telegram, aunque se sigan viendo en la lista de movimientos.
2. Dejar reglas, movimientos históricos y presupuestos en el árbol nuevo.

## No objetivos

- La marca hormiga y los eventos (piezas 2 y 3). **GastoHormiga queda como está** hasta la pieza 2, que la migra a la marca. *(Decisión del diseño: así no se pierde qué movimientos eran hormiga.)*
- Llevar la cuenta de cuánto te deben. El usuario lo descartó: basta con que no cuente como gasto.
- Una pantalla para administrar categorías. Las categorías siguen existiendo solo porque se usan en reglas o movimientos, como hoy.

## Anti-objetivos (cosas que harían fracasar esto aunque funcione)

- Perder la categoría, nota o subcategoría que el usuario asignó a mano en algún movimiento, salvo cuando se reemplaza a propósito según el mapeo de abajo.
- Que un préstamo o traspaso desaparezca de la lista de movimientos. Tiene que seguir viéndose.
- Que las compras de Préstamos hechas con tarjeta de crédito desaparezcan de la proyección de cuotas. La cuenta de la tarjeta llega igual. *(Decisión del diseño.)*

## Árbol

**Cuentan como gasto**
- Comida › Delivery (apps, para uno) · Fuera (calle o restorán)
- Supermercado (se mantienen sus subcategorías Tottus, Lider, SantaIsabel)
- Cuentas › Arriendo · Luz · Agua · Internet · PlanCel
- Transporte › Diario · Viajes
- Ocio › Tocatas · Steam · Show · Aliexpress · Twitch (se mantienen como están)
- Personal › Ropa · Gym · Ingles · Libros · Salud · Tecnología
- Subs
- Regalo › Visitas (comida que se lleva a una casa) · Detalles (el resto)
- Donaciones, Ahorro/Inversión, Efectivo
- GastoHormiga (temporal, hasta la pieza 2)

**No cuentan como gasto**
- Traspaso propio
- Préstamos › Papás · Ignacio · (otras personas, a mano)

## Comportamiento de "no cuenta como gasto"

- En el código hay un conjunto fijo `{"Traspaso propio", "Préstamos"}`. *(Decisión del diseño: es una constante y no algo configurable, porque cambia rara vez. Si hiciera falta más, se agrega una columna en la tabla de reglas o una tabla de categorías.)*
- Un movimiento cuya categoría **efectiva** (manual o por regla) está en ese conjunto se trata como `excluded` en: `budget_status`, `spending` (resumen de Telegram), `monthly_by_category` (dashboard e Insights), las sumas de `static/movements.html` y los filtros `!m.excluded` de `static/insights.html`.
- **Excepción, la proyección de cuotas** (la consulta en `db/__init__.py` cerca de la línea 476): ahí se sigue usando solo `m.excluded`. Una compra con tarjeta para los papás se paga igual en la factura.
- Para la UI, lo más simple es que `list_movements` devuelva un campo adicional (por ejemplo `not_spending`) y que el frontend lo trate igual que `excluded` para sumar y tachar. El checkbox "contar" queda como está, porque solo maneja el flag manual. Si hay una forma más simple de lograr esto, queda a criterio de quien lo construya.
- `spending()` hoy no hace join con las reglas. Hay que agregar el `_FROM_SQL` para conocer la categoría efectiva.
- La comparación es exacta con el nombre (con COLLATE NOCASE, como el resto).

## Mapeo de reclasificación

Se aplica sobre reglas (`category_rules`) y sobre los movimientos con categoría manual. Los que solo dependen de una regla se arreglan cambiando la regla.

| Hoy | Nuevo |
|---|---|
| Delivery (cualquier sub) | Comida › Delivery |
| Comida | Comida › Fuera |
| Papás, Papas | Préstamos › Papás |
| Transferencia: Ignacio Pedrero | Préstamos › Ignacio |
| Diego Varela con memo "ahorro vivienda" (todos los días 22, 10.000) | Ahorro/Inversión › Ahorro. **Regla nueva** con patrón `ahorro vivienda`, que funciona porque las reglas también buscan en el memo. A los que ya tienen categoría a mano se les deja la subcategoría Ahorro. |
| Diego Varela, el resto (Transferencia o Sin categoría) | Traspaso propio, **a mano en cada movimiento, sin regla**. El usuario prefiere que Telegram le pregunte cada vez. |
| Transferencia, todo lo demás (Daniela Varela, etc.) | Sin categoría, salvo los que tienen nota clara (ej. "Almuerzo cumple guty" → Comida › Fuera). Las reglas de Transferencia por persona se borran, salvo la de Ignacio. |
| Pasaje: LATAM, RECORRIDO, transfers de aeropuerto, notas con "vacaciones", "aeropuerto" o "natales" | Transporte › Viajes |
| Pasaje, todo lo demás (Uber, buses a San Felipe, Pullman, Turbus) | Transporte › Diario |
| LATAM.COM en Sin categoría | Transporte › Viajes |
| Personal › Pc, y notas "powerbank" y "carcasa…pal cel" | Personal › Tecnología |
| Regalo sin sub | Regalo › Detalles |
| Presupuesto Delivery 50.000 | Comida › Delivery 50.000 |

**Ya revisado en producción (28-12-2026):**
- Las categorías que existen hoy en reglas y movimientos son exactamente las del mapeo, más las que se mantienen. No hay otras.
- No hay ninguna regla para Uber. Los `PAYU *UBER TRIP` / `UBER` son viajes, categorizados a mano, y van a Transporte › Diario. *(Decisión del diseño: "UBER TRIP" corresponde a viajes; Uber Eats llega con otro nombre de comercio.)*
- Movimientos que ya tienen `excluded=1`:
  - Diego Varela (130 mil y 200 mil): van a Traspaso propio y quedan con `excluded=1`, sin efecto extra.
  - `MERPAGO*MERCADOLIBRE` (111.611, nota "Ignacio"): es un préstamo con tarjeta. Va a Préstamos › Ignacio y se le **quita** `excluded`, para que vuelva a aparecer en la proyección de cuotas.
  - Sebastian Jofre (534.722) y dos `PAYU *UBER TRIP` del 14-11: no se tocan, salvo que el usuario diga otra cosa en la tanda de casos dudosos.

**Casos dudosos que decide el usuario antes de migrar.** Sebastian Jofre (534 mil, excluido) y El script de migración los lista y se le preguntan en una sola tanda: SII (366 mil), MP *MERCADOPAGO NT, MERCADO PAGO 4 TCOM, Wise Jpm (sin categoría), BLUPOINT, FALABELLA, Servipag (¿cuentas de los papás → Préstamos › Papás?) y lo que quede en Sin categoría por más de 50 mil.

## Cómo se hace (restricciones)

- Producción está en sverva y se llega por `https://sverva.tailce3295.ts.net:8445` (sin auth, solo por la tailnet). La migración de datos se hace **por la API HTTP** (`PUT/DELETE /rules`, `PATCH /movements/{id}`, `PUT/DELETE /budgets`). No requiere sudo.
- Script de una sola vez, con un modo de prueba (*dry run*) que imprime cada cambio antes de aplicarlo. Antes de aplicar, se respalda en un archivo local lo que devuelven `GET /rules`, `GET /budgets` y `GET /expenses?limit=100000`.
- Orden: (1) deploy del código de "no cuenta como gasto": commit, pull en sverva, y el rebuild lo corre el usuario con sudo. (2) Correr la migración. (3) Revisar dashboard e Insights.
- `gg-config.json` es un export de respaldo. Se regenera después si el usuario quiere.
- Prueba: un test en `db/test_db.py` que confirme que un movimiento en "Préstamos" no suma en `budget_status`, `spending` ni `monthly_by_category`, y que sí sigue en la proyección de cuotas.

## Lo que queda a criterio de quien construye

- El nombre del campo y cómo se refleja en la UI (tachado como excluido, u otro estilo suave).
- Si el script de migración se guarda en el repo o es descartable. *(Sugerencia: descartable, fuera del repo.)*
- Cómo casar los patrones del mapeo con los nombres exactos de comercio.

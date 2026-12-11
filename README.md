# BayoSys v2.0

Terminal de producción y punto de venta para **Productos El Bayo**, un negocio de chicharrón de res artesanal. BayoSys usa Python, curses y SQLite para llevar los lotes de producción, las ventas y el inventario desde una terminal Linux.

`dev` es la rama de desarrollo. La prioridad es estabilizar la operación en terminal antes de desarrollar una interfaz gráfica.

## Arranque

Usa Linux con Python 3.10 o posterior y los módulos `curses` y `sqlite3`. El POS y el simulador usan un mínimo de 80 columnas por 24 filas. Para ver el diseño completo, usa 100 columnas por 30 filas.

```bash
git clone --branch dev https://github.com/LERomero777/bayoSys-v2.0.git
cd bayoSys-v2.0
python3 bayosys/main.py
```

Para imprimir en una **FMD POS58 por USB**, instala el controlador Python en un entorno virtual. La impresora debe estar conectada y accesible para tu usuario de Linux.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install 'python-escpos[usb]==3.1'
.venv/bin/python bayosys/main.py
```

Puedes generar tickets en texto y correr las pruebas sin conectar una impresora. [requirements.txt](requirements.txt) lista también las dependencias de desarrollo.

## Operación

| Menú | Uso |
| --- | --- |
| **1 · Registrar batch** | Captura el lote de producción y carga el chicharrón al inventario y registra la manteca en el pool a granel. |
| **2 · POS** | Abre la caja del lote activo. Permite vender, registrar gastos, consultar el inventario y gestionar pedidos de mayoreo. Pulsa **C** para revisar y confirmar el corte de caja. |
| **3 · Cierre del día** | Registra el cierre de producción y revisa los datos del día. |
| **4 · Análisis y reportes** | Consulta producción, costos, rendimientos e historial de cortes. |
| **5 · Simulador** | Explora rendimientos, costos y precios para distintos escenarios. |

El corte por lote descuenta el cambio del efectivo recibido. Una venta, anulación o gasto posterior vuelve a marcarlo como pendiente. Si la caja cambia entre la vista previa y la confirmación, BayoSys pide revisar los datos actualizados.

## Datos y pruebas

Los datos operativos se guardan en `~/bayosys/data/`.

| Ruta relativa | Contenido |
| --- | --- |
| `pos.db` | SQLite con tickets, inventario, movimientos, gastos, pedidos y cortes. |
| `config.json` y `proveedores.json` | Configuración del negocio y catálogo de proveedores. |
| `registros/` | Registros diarios de producción y cierre en JSON. |

Un clon o worktree adicional usa el mismo directorio de datos si conserva el mismo `HOME`. Para arrancar una caja de prueba con datos separados y correr la suite, ejecuta desde la raíz del repo:

```bash
HOME="$(mktemp -d)" python3 bayosys/main.py
HOME="$(mktemp -d)" python3 -m unittest discover -s tests
```

## Estado en `dev`

- **Corte por batch integrado.** Incluye vista previa, confirmación e historial. Los cortes tardíos se guardan sin una captura de stock.
- **Cobro e inventario en validación.** Los cambios de venta por monto, pago mixto, control de existencias y reimpresión están en un worktree de desarrollo fuera de `dev`. Quedan por validar la migración con una copia de la base del negocio y la reimpresión en la POS58 física.

# ETABS Report Tool

Aplicación de escritorio para Windows que genera el espectro de diseño de la Norma Técnica Peruana E.030, revisa un modelo de ETABS frente a esa norma y produce la memoria de cálculo en Word o PDF.

![Pantalla de bienvenida](docs/screenshot-welcome.png)

![Ejecución del programa](docs/screenshot-run.png)

> **Aviso.** Es una herramienta de apoyo. Los resultados deben ser revisados por el ingeniero responsable y no reemplazan su criterio ni la lectura de la norma.

## Qué hace

- **Espectro de diseño** por dirección (X e Y), con el factor Z según departamento, provincia y distrito.
- **Exportación a ETABS** en archivos `.txt` (periodo y aceleración, sin encabezado), en fracción de g o multiplicados por g en m/s², cm/s² o mm/s².
- **Revisión del modelo abierto en ETABS:**
  - derivas de entrepiso;
  - piso blando, masa, geometría vertical, torsión, esquinas entrantes y discontinuidad del diafragma;
  - clasificación del sistema estructural según el cortante que toman los muros;
  - análisis modal y cortante mínimo en la base;
  - combinación 100 % + 30 %, excentricidad accidental y coherencia del espectro cargado.
- **Memoria de cálculo** en Word, PDF o ambos, con portada configurable, vista previa y tabla de trazabilidad.
- **Generación por lote** de espectros para varios bloques, sin abrir la interfaz.

## Base normativa

Referencia: Norma Técnica E.030 "Diseño Sismorresistente" 2026 (RM N° 183-2026-VIVIENDA).

La pseudoaceleración espectral, en fracción de g, es:

```
Sa = Z · U · C · S / R        R = R0 · Ia · Ip
```

| Factor | Significado | Referencia en la E.030 |
|---|---|---|
| Z | Zona sísmica: 0.45, 0.35, 0.25 o 0.10 | Tabla N° 1 |
| S, TP, TL | Suelo y periodos del sitio | Tablas N° 4 y N° 5 |
| C | Amplificación sísmica | Art. 18, Tabla N° 6 |
| U | Uso o importancia | Tabla N° 7 |
| R0 | Coeficiente básico de reducción | Tabla N° 10 |
| Ia, Ip | Irregularidad en altura y en planta. Rige el menor valor de las dos direcciones | Art. 24, Tablas N° 11 y N° 12 |

El factor C se calcula por tramos:

| Periodo | C |
|---|---|
| T < 0.2·TP | 1 + 7.5·T/TP |
| 0.2·TP ≤ T ≤ TP | 2.5 |
| TP < T < TL | 2.5·TP/T |
| T ≥ TL | 2.5·TP·TL/T² |

Otras reglas aplicadas:

- **Derivas (Art. 50):** los resultados elásticos se multiplican por 0.75·R en estructuras regulares y por 0.85·R en irregulares.
- **Límites de deriva (Tabla N° 14):** concreto armado 0.007, acero 0.010, albañilería 0.005, madera 0.010 y muros de ductilidad limitada 0.004.
- **Cortante mínimo (Art. 44):** 80 % del cortante estático en estructuras regulares y 90 % en irregulares, con C/R ≥ 0.11 (Art. 34).
- **Modos de vibración (Art. 40):** la masa acumulada debe llegar al 90 % en cada dirección.
- **Dirección del sismo (Art. 28 y 45):** 100 % en una dirección más 30 % en la perpendicular, con excentricidad accidental de 5 %.
- **Restricciones:** sistemas admitidos por categoría y zona (Tabla N° 9) e irregularidades no permitidas (Tabla N° 13).

Irregularidades que se detectan a partir del modelo:

| Irregularidad | Criterio | Factor |
|---|---|---|
| Piso blando | Rigidez menor que 70 % de la del piso superior, o que 80 % del promedio de los tres superiores | Ia = 0.75 |
| Piso blando extremo | Los mismos criterios, con 60 % y 70 % | Ia = 0.50 |
| Masa o peso | Peso mayor que 1.5 veces el de un piso adyacente | Ia = 0.90 |
| Geometría vertical | Dimensión en planta mayor que 1.3 veces la de un piso adyacente | Ia = 0.90 |
| Torsión | Deriva máxima mayor que 1.3 veces la promedio, si supera el 50 % del límite | Ip = 0.75 |
| Torsión extrema | Lo mismo, con 1.5 veces | Ip = 0.60 |
| Esquinas entrantes | Entrante mayor que 20 % de la planta en ambas direcciones | Ip = 0.90 |
| Discontinuidad del diafragma | Aberturas mayores que 50 % del área bruta | Ip = 0.85 |

## Requisitos

| Componente | Necesario para | Versión probada |
|---|---|---|
| Windows | Toda la aplicación (usa COM) | Windows 11 |
| Python 3.12 o superior | Toda la aplicación | 3.12.6 |
| Paquetes de `requirements.txt` | Toda la aplicación | Las indicadas en el archivo |
| ETABS, con el modelo abierto y analizado | Revisión del modelo | 22.1.0 |
| Microsoft Word | Exportar a PDF y "Vista Fiel (Word)" | Microsoft 365 (16.0) |

Sin ETABS se pueden usar el espectro, su exportación, el generador por lote y una memoria con solo los parámetros sísmicos y el espectro. Sin Word se puede exportar el `.docx`, pero no el PDF.

## Instalación

En PowerShell:

```powershell
git clone https://github.com/EgorPajuelo19/ETABS_Report_Tool.git
cd ETABS_Report_Tool
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Ejecución

### Interfaz gráfica

```powershell
.\.venv\Scripts\python.exe main.py
```

Se abre la pantalla de bienvenida. Pulse *Iniciar Programa* para continuar o `Esc` para salir.

1. **Ubicación:** datos del proyecto, distrito, perfil de suelo y categoría.
2. **Estructura:** sistema estructural en X e Y.
3. **Irregularidades:** marque las que correspondan. El espectro se recalcula al instante.
4. **ETABS Auditoría:** pulse *Conectar ETABS*, elija los casos de peso, sismo y deriva, y pulse *VERIFICAR TODO*.
5. **Generar Reporte:** configure la portada, pulse *GENERAR BORRADOR*, revise la vista previa y pulse *EXPORTAR REPORTE*.

Durante la verificación la aplicación cambia las unidades de ETABS a tonf-m y selecciona todos los casos para leer las tablas. Al terminar restaura ambas cosas. No edita ni guarda el modelo.

Archivos que genera:

| Acción | Archivos | Ubicación |
|---|---|---|
| *EXPORTAR TXT* | `<nombre>.txt` con los parámetros y ambos espectros, y `<nombre>_X_ETABS_<unidad>.txt` y `<nombre>_Y_ETABS_<unidad>.txt` para importar en ETABS | La que elija |
| *EXPORTAR REPORTE* | `<código>_MC_<proyecto>.docx`, `.pdf` o ambos | `output/reports` por defecto |

Los datos de la sesión se guardan en `last_session.json`, `company_profile.json` y `report_config.json`. Contienen información del proyecto y rutas del equipo, por eso están excluidos en `.gitignore`.

### Generador por lote

Prepare un archivo JSON, por ejemplo `config.json`, guardado en UTF-8 sin BOM, y ejecute:

```powershell
.\.venv\Scripts\python.exe generar_espectros_lote.py config.json
```

Los resultados quedan en la carpeta `salida`, junto al JSON. Para usar otra, agregue su ruta al final del comando.

| Campo | Obligatorio | Valores |
|---|---|---|
| `ubicacion` | Sí, salvo que indique `Z` | `departamento`, `provincia` y `distrito`, con tildes |
| `suelo` | Sí | `S0`, `S1`, `S2`, `S3` o `S4` (S4 en zona 4 exige indicar `S`) |
| `categoria` | Sí | `A - Edificaciones Esenciales`, `B - Edificaciones Importantes` o `C - Edificaciones Comunes` |
| `casos` | Sí | Lista de bloques, cada uno con `nombre`, `sistema_x` y `sistema_y` |
| `ia_x`, `ia_y`, `ip_x`, `ip_y` | No (1.0) | Factores de irregularidad por dirección |
| `Z` | No | 0.45, 0.35, 0.25 o 0.10 |
| `U`, `S`, `Tp`, `Tl`, `R0_x`, `R0_y` | No | Reemplazan el valor de la norma |
| `T_max` | No (10.0) | Periodo final del espectro, en segundos |

Cada bloque puede tener su propio valor de cualquier campo general.

<details>
<summary>Nombres válidos para <code>sistema_x</code> y <code>sistema_y</code></summary>

| Sistema | R0 |
|---|---|
| `Acero: Pórticos Especiales (SMF)` | 8 |
| `Acero: Pórticos Intermedios (IMF)` | 5 |
| `Acero: Pórticos Ordinarios (OMF)` | 4 |
| `Acero: SCBF` | 7 |
| `Acero: OCBF` | 4 |
| `Acero: EBF` | 8 |
| `Concreto Armado: Pórticos` | 8 |
| `Concreto Armado: Dual` | 7 |
| `Concreto Armado: Muros Estructurales` | 6 |
| `Concreto Armado: Muros de Ductilidad Limitada` | 3.5 |
| `Albañilería Armada o Confinada` | 3 |
| `Madera` | 7 |

</details>

### Pruebas

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## Ejemplo de entrada y salida (generador por lote)

Entrada (`config.json`):

```json
{
  "ubicacion": {"departamento": "LIMA", "provincia": "LIMA", "distrito": "LIMA"},
  "suelo": "S2",
  "categoria": "C - Edificaciones Comunes",
  "casos": [
    {"nombre": "BLOQUE-A", "sistema_x": "Concreto Armado: Pórticos", "sistema_y": "Concreto Armado: Dual"},
    {"nombre": "BLOQUE-B", "sistema_x": "Concreto Armado: Dual", "sistema_y": "Concreto Armado: Dual", "ip_x": 0.75}
  ]
}
```

Salida en consola (se omiten las líneas `[EXPORT]`):

```
[OK] BLOQUE-A: Z=0.45 U=1.0 S=1.1 Tp=0.6 Tl=2.0 Rx=8.00 Ry=7.00 -> Sa_max X=0.1547g Y=0.1768g
[OK] BLOQUE-B: Z=0.45 U=1.0 S=1.1 Tp=0.6 Tl=2.0 Rx=5.25 Ry=5.25 -> Sa_max X=0.2357g Y=0.2357g
```

En BLOQUE-B la irregularidad se declara solo en X, pero reduce R en ambas direcciones (Art. 24.3).

Si un sistema o una irregularidad no están permitidos, se muestra además una línea `[AVISO]` y el texto queda en la columna `avisos` de `resumen_espectros.csv`.

Archivos generados:

```
Espectro_BLOQUE-A.png      Espectro_BLOQUE-A_X.txt    Espectro_BLOQUE-A_Y.txt
Espectro_BLOQUE-B.png      Espectro_BLOQUE-B_X.txt    Espectro_BLOQUE-B_Y.txt
resumen_espectros.csv
```

Primeras líneas de `Espectro_BLOQUE-A_X.txt` (periodo en s y Sa en g, separados por tabulación):

```
0.000000	0.061875
0.020000	0.077344
0.040000	0.092813
```

Para importarlo en ETABS: *Define > Functions > Response Spectrum > From File*, opción *Period vs Value*, con 0 líneas de encabezado. Como Sa está en g, el *Scale Factor* del caso espectral debe incluir la gravedad en las unidades activas de ETABS. En metros:

| Caso | U1 (espectro X) | U2 (espectro Y) |
|---|---|---|
| Sismo X | 9.80665 | 2.942 (30 %) |
| Sismo Y | 2.942 (30 %) | 9.80665 |

## Ejemplo con un modelo de ETABS

Resultados de un modelo académico de pórticos de concreto armado de 3 pisos, leídos con ETABS 22.1.0. Los datos del proyecto (nombre, cliente, ingeniero y ubicación) son ficticios.

Parámetros: Z = 0.45, U = 1.0, S = 1.1, TP = 0.6 s, TL = 2.0 s y R = 8 en ambas direcciones. Casos elegidos: `P D+0.25L` (peso), `SXDIN` y `SYDIN` (sismo), `DERIVA XX` y `DERIVA YY` (deriva, ya amplificadas por 0.75·R = 6).

| Verificación | X | Y |
|---|---|---|
| Deriva máxima (límite 0.007) | 0.00664, cumple | 0.00462, cumple |
| Periodo del modo con mayor masa participante | 0.3780 s (86.18 %) | 0.3680 s (46.62 %) |
| Cortante dinámico en la base | 28.23 tonf | 24.73 tonf |
| Cortante mínimo (80 % del estático) | 26.46 tonf | 26.46 tonf |
| Sistema detectado | Pórticos (R0 = 8) | Pórticos (R0 = 8) |

En Y el cortante dinámico es menor que el mínimo, y la aplicación reconoce que la combinación `SYDIN DISEÑO` (×1.07) ya lo cubre. No se detectaron irregularidades en las verificaciones automáticas.

![Verificación de derivas en ETABS Auditoría](docs/screenshot-etabs.png)

Tres páginas de la memoria exportada (portada, derivas e irregularidades):

![Memoria de cálculo exportada](docs/screenshot-memoria.png)

## Otras pantallas

**Estructura:** sistema estructural y resumen de R.

![Sistema estructural y resumen de R](docs/screenshot-estructura.png)

**Irregularidades:** matriz por dirección y espectro resultante.

![Matriz de irregularidades](docs/screenshot-irregularidades.png)

**Generar Reporte:** editor de portada y vista previa.

![Editor de portada](docs/screenshot-reporte.png)

## Estructura del repositorio

```
main.py                      Punto de entrada de la interfaz
generar_espectros_lote.py    Generador de espectros por línea de comandos
analysis/                    Espectro, derivas, irregularidades, modal y reglas E.030
config/                      Tablas normativas y datos de proyecto, empresa y reporte
data/                        Zonificación sísmica por distrito (Excel)
database/                    Lectura de la zonificación
etabs/                       Conexión con la API de ETABS y lectura de tablas
gui/                         Interfaz PyQt6, pantalla de bienvenida y logo
report/                      Memoria en Word y PDF, portadas y gráficos
utils/                       Rutas, escritura segura y exportación
tests/                       Pruebas automáticas
docs/                        Capturas de este documento
requirements.txt             Dependencias con versiones fijas
```

## Problemas frecuentes

| Mensaje o síntoma | Qué hacer |
|---|---|
| "ETABS no está abierto" | Abra ETABS con el modelo cargado y pulse *Conectar ETABS* |
| "ETABS está abierto pero no respondió a la conexión" | Cierre los diálogos abiertos en ETABS y ejecute ambos programas con el mismo nivel de permisos |
| "Faltan resultados de análisis" | Ejecute *Analyze > Run Analysis* en ETABS y vuelva a verificar |
| "Zonificación no disponible" | Compruebe que exista `data/BD_Zonificacion.xlsx` y reinstale `requirements.txt` |
| "No se pudo convertir a PDF mediante Microsoft Word" | Compruebe que Word esté instalado y se abra sin diálogos pendientes, o exporte en `.docx` |

## Limitaciones

- Funciona solo en Windows. La revisión del modelo se probó con ETABS 22.1.0; otras versiones pueden nombrar distinto las tablas.
- **Piso débil** es informativo: la norma compara resistencias y la aplicación solo muestra el cortante de entrepiso.
- **Discontinuidad de los sistemas resistentes** y **sistemas no paralelos** no se detectan; debe marcarlos el usuario.
- **Diafragma:** si una sección neta es menor que 50 % de la dimensión total, el resultado es "REVISAR" y decide el ingeniero.
- **S, TP y TL** usan los valores que la norma fija cuando no se conoce Vs30. La interfaz no interpola con Vs30; el generador por lote acepta valores propios (`S`, `Tp`, `Tl`).
- El suelo S4 en zona 4 exige un estudio de sitio, cuyos valores se ingresan a mano.
- La **categoría A** se evalúa como A2. El caso A1 en zonas 4 y 3, que exige aislamiento sísmico, no está cubierto.
- La clasificación del sistema se evalúa en el primer nivel sobre los sótanos. Un nivel se reconoce como sótano por su nombre (por ejemplo, "Sótano 1", "Subsuelo" o "S1") o por tener elevación menor o igual a 0 en ETABS. Si su modelo no cumple ninguna de las dos, revise el resultado.
- El porcentaje de muros requiere *Pier Labels* asignados y es aproximado en casos espectrales.
- El generador por lote avisa si el sistema o la irregularidad no están permitidos (Tablas N° 9 y N° 13), pero no detiene el cálculo. No conoce el número de pisos ni la altura, así que no aplica la excepción para edificios bajos de categoría C en zona 2.

## Licencia

Publicado bajo la licencia MIT. Consulte el archivo [LICENSE](LICENSE).

Las dependencias se instalan aparte y conservan sus propias licencias. Entre ellas, PyQt6 usa GPL 3.0 y PyMuPDF usa AGPL 3.0, lo que debe tenerse en cuenta si se distribuye un ejecutable que las incluya.

ETABS es un producto de Computers and Structures, Inc. (CSI). Este proyecto es independiente y no está afiliado a CSI.

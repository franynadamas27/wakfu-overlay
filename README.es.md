# Wakfu Combat Insights

[English](README.md)

Overlay y panel de escritorio que muestran qué hizo cada uno en un combate de
[Wakfu](https://www.wakfu.com): daño, curas, armadura, hechizos, reducciones de resistencia y
bonificaciones. Enseña la clasificación mientras juegas y guarda cada combate para estudiarlo y
compararlo después.

![Dashboard con un combate simulado](docs/images/summary.png)
![Overlay con un combate simulado](docs/images/overlay.png)

> **Proyecto no oficial de la comunidad.** No está afiliado a Ankama.

## Qué hace

- Lee el registro de texto que escribe el propio juego. No toca el proceso del juego, su memoria,
  sus archivos ni su tráfico de red, y nunca envía teclas ni clics.
- Paneles flotantes con la métrica que elijas, modo que deja pasar los clics y atajos globales.
- Dashboard con resumen, combate actual, historial, comparador, jugadores, estadísticas globales,
  configuración y diagnóstico de datos.
- Exporta a PDF, PNG, SVG, CSV y JSON, con la opción de ocultar los nombres de los jugadores.
- Funciona sin conexión. Nada sale de tu equipo y los mensajes de chat se descartan sin guardarse.
- Interfaz en español, inglés y francés.

## Requisitos

- Windows 10 u 11 de 64 bits.
- Wakfu en **español**. El registro se escribe en el idioma del cliente y solo está verificado el
  formato español.
- El juego en ventana o ventana sin bordes. El overlay es una ventana normal, así que la pantalla
  completa exclusiva lo tapa.

## Instalación

Descarga el archivo que termina en `windows-x64.exe` de la
[última versión](https://github.com/franynadamas27/wakfu-overlay/releases/latest) y ábrelo. No hay
que instalar nada. El programa no está firmado, así que Windows SmartScreen muestra un aviso: pulsa
«Más información» y después «Ejecutar de todas formas». Para comprobar la descarga, compárala con
`SHA256SUMS.txt`.

Para ejecutarlo desde el código:

```powershell
git clone https://github.com/franynadamas27/wakfu-overlay
cd wakfu-overlay
uv sync
uv run wakfu-insights
```

Hace falta [uv](https://docs.astral.sh/uv/). Para crear el ejecutable y el ZIP portátil en `dist/`,
usa `uv run python scripts/build.py`.

## Uso

1. Abre la aplicación y combate. El registro de una instalación de Steam o del Ankama Launcher se
   encuentra solo; si no, elígelo en Configuración.
2. Con `uv run wakfu-insights --demo` verás un combate simulado sin abrir el juego.
3. `Ctrl+Alt+W` muestra u oculta el overlay. `Ctrl+Alt+E` deja pasar los clics a través de él.
4. Al cerrar el dashboard, el overlay y el icono de la bandeja siguen funcionando. Para salir, usa
   el icono de la bandeja.

Abre la aplicación **antes** del combate. La lista de participantes solo se escribe al empezar, y
sin ella hay que deducir los equipos.

`--tray` arranca sin el dashboard. Los datos se guardan en `%LOCALAPPDATA%\WakfuCombatInsights`.

## ¿Son fiables los números?

Las cantidades, los objetivos y los elementos salen tal cual del registro. **El autor de cada
golpe no**: el registro nunca lo dice, así que se deduce del último hechizo lanzado. Las rondas
también se deducen. Cada valor indica si es registrado, deducido, estimado o desconocido. Más
detalles en [qué contiene el registro](docs/DATA_SOURCE_ANALYSIS.md) y
[cómo se calcula cada métrica](docs/METRICS.md) (en inglés).

Límites conocidos:

- La vida de los enemigos, sus resistencias base, la dificultad, el Stasis y la mazmorra no
  constan en el registro.
- El «daño por soporte» es una estimación. Necesita el % de daños infligidos de cada personaje, que
  introduces tú, y supone que los efectos duran un turno.
- Dos luchadores con el mismo nombre no se distinguen y se suman.
- La armadura absorbida y la curación sobrante no constan en el registro.

## Licencia

[Apache-2.0](LICENSE). Los componentes de otros proyectos están en
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md). Wakfu es una marca de Ankama.

# Talky — voz a texto privada

**Talky** convierte la voz en texto totalmente en su dispositivo. Está construido sobre el motor de código abierto [TinyASR](https://github.com/dkaraush/tinyasr) (Apache-2.0) y ejecuta su versión WebAssembly dentro del navegador: ningún audio, texto ni dato personal sale nunca de su ordenador.

**Demo en vivo:** **https://talky.kanar.ir/** · espejo en Cloudflare Pages: https://talky-ddm.pages.dev/

| | |
|---|---|
| Idiomas | 75 idiomas y escrituras en 37 paquetes oficiales de TinyASR (persa, inglés y ruso primero; la lista completa está en la app) |
| Procesamiento | 100 % local — WebAssembly en el navegador, no se envía nada |
| Modelos | ~30–38 MB por paquete; se descargan una vez, se verifican y se guardan para usarlos sin conexión |
| Reproducción por palabra | Pulse cualquier palabra para escuchar ese momento de la grabación |
| Privacidad | Sin cuenta, sin telemetría, sin scripts de terceros |

![Uso de Talky: grabar, leer el texto en vivo, pulsar una palabra para escucharla](docs/assets/talky-usage.gif)

## Idiomas de este README

[English](README.md) · [فارسی](README.fa.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · **Español** · [Français](README.fr.md) · [Deutsch](README.de.md) · [हिन्दी](README.hi.md) · [Türkçe](README.tr.md) · [中文](README.zh.md)

## Funciones

- **Transcripción en vivo** con el motor de streaming oficial de TinyASR: las palabras aparecen mientras habla, cada frase se vuelve a decodificar con el contexto completo y el texto final lleva puntuación, mayúsculas y marcas de tiempo por palabra.
- **Detección automática de idioma** (tinylid) o un idioma fijo a su elección; persa, inglés y ruso a un clic.
- **Reproducción a nivel de palabra** — pulse una palabra para oír la grabación desde su marca exacta, con la palabra actual resaltada.
- **Archivos de audio y vídeo** — suelte un archivo en la página para transcribirlo (memoria acotada; archivos de una hora no son problema).
- **Pase final opcional de mayor precisión** (beam 4) tras detener la grabación.
- **Biblioteca** — las grabaciones y los textos permanecen en su dispositivo; editar, buscar, copiar, compartir y exportar TXT / SRT / VTT / JSON.
- **Gestor de modelos** — espacio usado, eliminar paquetes, importar un archivo de modelo `.tzf`, elegir el origen de descarga.
- **Sin conexión** — una vez guardado el modelo, Talky funciona sin internet; instalable como PWA.
- **Temas** (claro/oscuro), interfaz en persa e inglés, atajos de teclado configurables.
- **Aplicaciones de escritorio y Android** — véase [Escritorio y móvil](#escritorio-y-móvil).

## Por qué Talky es tan rápido como la demo oficial

Talky usa exactamente los mismos binarios WebAssembly y scripts de worker que la demo web oficial de TinyASR (idénticos byte a byte, verificado con sha256), los mismos archivos de modelo y la misma cadena de audio, así que las transcripciones son idénticas y la velocidad es la misma. En una comparación controlada en la misma máquina (mismo archivo, mismo modelo, mismo navegador) el motor alcanzó un factor de 16,9× el tiempo real en Talky frente a 16,1× en la demo. Versiones anteriores de Talky parecían más lentas porque animaciones CSS decorativas mantenían ocupado el compositor del navegador y dejaban sin CPU a los hilos del motor; ahora Talky no hace nada en reposo (medido: 0 ms de CPU en 3 segundos). Detalles: [EXECUTION_LOG.md](docs/engineering/EXECUTION_LOG.md), [TEST_RESULTS.md](docs/engineering/TEST_RESULTS.md).

## Uso

1. Abra https://talky.kanar.ir/ y elija el idioma hablado (o deje *Detección automática*). El paquete de idioma (~35 MB) se descarga una vez y se verifica antes de guardarse.
2. Pulse **Empezar a grabar** (o `R`) y hable. Pulse de nuevo para detener. `P` pausa.
3. Pulse cualquier palabra de la transcripción para escuchar esa parte de la grabación.
4. Edite, copie, comparte o exporte el texto desde la barra de herramientas.

**Requisitos del navegador:** un Chrome, Edge, Firefox o Safari actualizado con WebAssembly y AudioWorklet. La inferencia multihilo necesita `SharedArrayBuffer`, que el sitio habilita mediante cabeceras de aislamiento entre orígenes; sin ella Talky funciona con un solo hilo (aún varias veces más rápido que el tiempo real en un ordenador moderno).

**Atajos de teclado:** `R` iniciar/detener · `P` pausa/reanudar · `/` buscar · `T` tema · `L` idioma de la interfaz · `Esc` cerrar diálogos. Pueden cambiarse en Ajustes.

## Privacidad

- El audio se captura con la Web Audio API y se reconoce en workers WebAssembly de su página; nunca se sube.
- Los textos y (opcionalmente) las grabaciones se guardan solo en su navegador (localStorage / IndexedDB). Desactive *Conservar el audio grabado* en Ajustes si no desea guardar grabaciones; eliminar una nota elimina también su audio.
- Las únicas peticiones de red son los archivos de la propia app y los modelos de lenguaje desde las fuentes oficiales de TinyASR (Hugging Face y luego el espejo de GitHub Pages). Sin analítica, sin cookies y sin scripts de terceros.
- Auditoría completa: [SECURITY_AUDIT.md](docs/engineering/SECURITY_AUDIT.md).

## Escritorio y móvil

- **Escritorio (Linux, Windows, macOS):** una app nativa Tauri sobre el mismo motor — bandeja del sistema, atajos globales **mantener para grabar** y **iniciar/detener** (configurables), texto en vivo con reproducción por palabra, descargas de modelos verificadas e **insertar texto en cualquier aplicación** (el portapapeles se restaura). La compilación de Linux está construida y probada; los instaladores de Windows y macOS los genera CI ([desktop/README.md](desktop/README.md), [arquitectura](docs/engineering/DESKTOP_ARCHITECTURE.md)) y se publican en [Releases](https://github.com/Amirmpm/Talky/releases/tag/v3.0.0) cuando superan sus pruebas(los instaladores de 3.0.0 están publicados, sin firma).
- **Android:** app nativa con grabación y reconocimiento locales, gestión de modelos, edición y reproducción por palabra. El APK sin firmar de la versión 3.0.0 está en la página [Releases](https://github.com/Amirmpm/Talky/releases/tag/v3.0.0) (compilado en CI; aún sin probar en un dispositivo).

## Limitaciones conocidas

- Se reconoce un idioma por grabación; el modelo se elige automáticamente o por usted. Las palabras inglesas dentro de habla persa las reconoce el paquete persa (y viceversa donde el paquete lo permite), pero cambiar a otro idioma no relacionado a mitad de la grabación inicia un párrafo nuevo.
- Las palabras parciales en vivo son decodificaciones voraces y pueden cambiar hasta que la frase se finaliza; el texto confirmado es el resultado con contexto completo.
- El texto en vivo y la transcripción de archivos usan decodificación voraz (el valor por defecto de la demo). El pase final opcional (beam 4) puede mejorar grabaciones difíciles a costa de velocidad.
- El navegador puede expulsar los modelos en caché bajo presión de almacenamiento; el diálogo Modelos muestra si el almacenamiento es persistente.
- Cantar y las letras de canciones son mucho más difíciles que el habla para un modelo de este tamaño.
- Escritorio: las compilaciones no están firmadas; la inserción de texto usa pulsaciones sintéticas (X11 en Linux, no Wayland) y no puede conservar *archivos* copiados en el portapapeles; la transcripción de archivos solo lee WAV.

## Desarrollo

```
index.html            la página + los scripts del motor TinyASR (idénticos byte a byte al original) como bloques de texto
css/app.css           estilos (claro/oscuro), sin animaciones en reposo
js/                   módulos ES: engine, recorder, transcript (modelo + renderizador + reproducción), models (almacén), store, i18n, app
wasm/                 compilaciones WebAssembly del motor (un hilo / hilos × SIMD / relaxed SIMD)
tests/harness/        banco de pruebas diferencial contra la demo oficial
tests/web/            pruebas Playwright: ciclo del micrófono, rendimiento de renderizado, almacén de modelos, CPU en reposo
desktop/              la app de escritorio (Tauri 2) sobre el núcleo Rust común core/talky-core
docs/engineering/     arquitectura, resultados de pruebas, benchmarks, auditoría de seguridad, limitaciones, lista de tareas y registro de ejecución
```

Ejecución local: `python3 serve.py 8766` (sirve la carpeta con las cabeceras de aislamiento entre orígenes que necesita el motor multihilo). Pruebas: `tests/web/*.py` (Python 3 + Playwright).

## Créditos y licencia

Talky es una edición personalizada de la demo web de [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) (Apache License 2.0). El motor WebAssembly, los scripts de worker incrustados en `index.html` y el manifiesto de modelos están copiados del proyecto original; la interfaz, el grabador, el modelo de transcripción, el almacén de modelos y las pruebas son de Talky. Los modelos de voz (`tinyasr`, `tinylid`, `tinypar`, Silero VAD) pertenecen al proyecto TinyASR y se descargan de sus fuentes oficiales; los datos de entrenamiento son principalmente [YODAS](https://huggingface.co/datasets/espnet/yodas3) (CC BY 3.0). Talky se publica bajo Apache License 2.0 (véase [LICENSE](LICENSE)).

## Capturas de pantalla

| Interfaz principal | Grabando con transcripción en vivo |
|---|---|
| ![Interfaz principal](docs/assets/02-main-interface.png) | ![Grabación](docs/assets/03-recording-live-transcription.png) |

| Texto final y reproducción por palabra | Tema oscuro |
|---|---|
| ![Reproducción por palabra](docs/assets/05-word-playback.png) | ![Oscuro](docs/assets/08-dark-theme.png) |

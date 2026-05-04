# Sistema Web de Deteccion de Granos de Cafe

Proyecto para registrar productores de cafe y procesar muestras desde una interfaz web en PHP, usando Python + YOLO para clasificar granos en:

- `sano`
- `con_broca`
- `coco`

## Como funciona

1. Inicias sesion en la web.
2. Creas o editas productores.
3. Entras a la ficha de un productor.
4. Tomas una nueva muestra desde la misma web.
5. Puedes usar la camara del navegador o subir una imagen.
6. PHP envia la imagen a Python.
7. Python procesa la muestra con `modelo_cafe.pt`.
8. El sistema guarda automaticamente los conteos, la confianza y la imagen procesada.

## Requisitos

- Windows
- PHP 8 con `pdo_sqlite`
- Python 3.12
- Modelo entrenado `modelo_cafe.pt` en la raiz del proyecto

## Instalacion

### 1. Instalar dependencias de Python

Desde la raiz del proyecto:

```powershell
python -m pip install -r requirements.txt
```

### 2. Verificar PHP

Este proyecto se estuvo ejecutando con:

```powershell
C:\xampp\php\php.exe
```

Si usas otra instalacion de PHP, ajusta el comando de arranque.

### 3. Levantar la web

```powershell
C:\xampp\php\php.exe -S localhost:8000 -t web/public
```

Luego abre:

[http://localhost:8000/login](http://localhost:8000/login)

## Credenciales iniciales

- Usuario: `admin`
- Contrasena: `admin123`

## Estructura importante

- `web/public/index.php`: rutas y flujo web principal
- `web/src/Support/PythonLauncher.php`: puente PHP -> Python
- `detect_web.py`: detector sin GUI para uso web
- `app.py`: interfaz Python original
- `4_label_manual.py`: etiquetado manual de varios granos por imagen
- `modelo_cafe.pt`: modelo entrenado
- `web/storage/coffee_system.sqlite`: base de datos local

## Etiquetado manual de granos mezclados

Si tienes fotos con varios granos y quieres marcar cada uno manualmente:

```powershell
python 4_label_manual.py
```

Tambien puedes apuntar a otra carpeta de entrada:

```powershell
python 4_label_manual.py --input-dir data\imagenes --output-dir data\etiquetado_manual
```

La herramienta:

- permite abrir cualquier carpeta desde un boton en la interfaz
- dibuja varias cajas por imagen
- asigna la clase con `1`, `2` o `3`
- guarda etiquetas YOLO en `data/etiquetado_manual/labels`
- copia las imagenes a `data/etiquetado_manual/images`
- exporta recortes por clase en `data/etiquetado_manual/crops`

## Notas

- La deteccion principal ya corre dentro del flujo web.
- `app.py` se conserva, pero el flujo recomendado del sistema es el detector web.
- Las imagenes subidas, resultados y logs quedan dentro de `web/storage`.

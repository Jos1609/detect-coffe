# Modulo web PHP

Este modulo permite gestionar productores y procesar muestras de cafe directamente desde la web, usando Python como motor de deteccion.

## Requisitos

- PHP 8 con `pdo_sqlite`
- Python 3.12 accesible en el sistema
- Dependencias de `requirements.txt` instaladas
- Archivo `modelo_cafe.pt` en la raiz del proyecto

## Instalacion

### Python

```powershell
python -m pip install -r requirements.txt
```

### PHP

Se uso esta ruta:

```powershell
C:\xampp\php\php.exe
```

## Ejecutar

Desde la raiz del proyecto:

```powershell
C:\xampp\php\php.exe -S localhost:8000 -t web/public
```

Abrir:

[http://localhost:8000/login](http://localhost:8000/login)

## Credenciales iniciales

- Usuario: `admin`
- Contrasena: `admin123`

## Flujo de uso

1. Inicia sesion.
2. Crea o elige un productor.
3. Entra a su ficha.
4. En el bloque `Detector web de nueva muestra`, activa camara o sube imagen.
5. Procesa la muestra.
6. El sistema guarda:
   - conteo de `sano`
   - conteo de `con_broca`
   - conteo de `coco`
   - confianza promedio
   - imagen procesada

## Archivos generados

- Base de datos: `web/storage/coffee_system.sqlite`
- Subidas: `web/storage/uploads`
- Resultados procesados: `web/storage/detections`
- Logs: `web/storage/logs/detection.log`
- Sesiones: `web/storage/sessions`

## Si algo falla

- Revisa que `python` funcione en consola.
- Revisa que `modelo_cafe.pt` exista en la raiz.
- Revisa el log:

`web/storage/logs/detection.log`

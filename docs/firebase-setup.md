# Crear el proyecto Firebase "lotoros"

1. Entrar a https://console.firebase.google.com y "Crear un proyecto" con el nombre `lotoros`.
   Google Analytics: no hace falta. Plan: Spark (gratis).
2. Compilación → Firestore Database → Crear base de datos → modo producción →
   ubicación `southamerica-east1` (San Pablo).
3. Compilación → Authentication → Comenzar → habilitar el proveedor **Google**.
4. Configuración del proyecto → General → "Agregar app" → Web (`</>`), nombre `lotoros-web`.
   Copiar el bloque `firebaseConfig` (no es secreto: va en la web).
5. Configuración del proyecto → Cuentas de servicio → "Generar nueva clave privada".
   Ese JSON va al secreto `GCP_SA_KEY` del repo y **no se comparte por chat**.
6. Con el mail de esa cuenta de servicio (termina en `iam.gserviceaccount.com`):
   compartir como **Lector** la carpeta de LoToROS, "Tablero-de-ruta_Clientes-actualizado"
   y "LoToROS - Zonas por camión".

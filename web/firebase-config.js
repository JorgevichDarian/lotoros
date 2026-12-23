// Configuración pública de la app web de Firebase (proyecto lotoros-c0308).
// No es secreta: la protección de los datos está en las reglas de Firestore y en el login.
export const firebaseConfig = {
  apiKey: "AIzaSyBoBbxtXMDXw7bevierGefqji9t6gAygFQ",
  authDomain: "lotoros-c0308.firebaseapp.com",
  projectId: "lotoros-c0308",
  storageBucket: "lotoros-c0308.firebasestorage.app",
  messagingSenderId: "660260348052",
  appId: "1:660260348052:web:4161b41cb28f7582151481",
};

// URL de la aplicación web de Apps Script que lanza las corridas (apps-script/puente.gs).
// Es pública a propósito: el script solo actúa con el login de un usuario habilitado.
// Vacía = el botón abre la página del workflow en GitHub.
export const puenteUrl = "https://script.google.com/macros/s/AKfycbybu8MArDmmpKJe4yaThWnDYgJ14buIPbQzaVRk-8vI9JafCRh10xeaDZmR4UEZ9Pls9Q/exec";

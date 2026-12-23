/**
 * LoToROS · puente entre la web y GitHub Actions.
 *
 * La web (GitHub Pages) no puede guardar claves, así que el botón "Optimizar rutas" le pide a
 * este script, publicado como aplicación web de Darian, que lance el workflow "ruteo".
 *
 * Seguridad:
 *  - Solo lanza la corrida si el pedido trae un token de login de Firebase de alguien habilitado:
 *    se comprueba leyendo usuarios/{email} en Firestore CON ESE TOKEN (Firestore valida la firma
 *    y las reglas solo dejan leer el propio documento a usuarios habilitados).
 *  - El token de GitHub vive en las Propiedades del script (GITHUB_TOKEN), nunca en el código.
 *    Token de acceso detallado ("fine-grained"), solo repo lotoros, permiso Actions: lectura y escritura.
 */
var PROYECTO = 'lotoros-c0308';
var REPO = 'JorgevichDarian/lotoros';
var WORKFLOW = 'ruteo.yml';

function doPost(e) {
  try {
    var p = JSON.parse(e.postData.contents || '{}');
    var email = emailHabilitado_(p.idToken);
    if (!email) return json_({ ok: false, error: 'Tu cuenta no está habilitada en LoToROS.' });
    if (!/^\d{4}-\d{2}-\d{2}$/.test(p.fecha || '')) return json_({ ok: false, error: 'Fecha inválida.' });
    var modo = p.modo === 'ocupacion' ? 'ocupacion' : 'todos';
    var token = PropertiesService.getScriptProperties().getProperty('GITHUB_TOKEN');
    if (!token) return json_({ ok: false, error: 'Falta configurar GITHUB_TOKEN en el puente.' });
    var r = UrlFetchApp.fetch('https://api.github.com/repos/' + REPO + '/actions/workflows/' + WORKFLOW + '/dispatches', {
      method: 'post',
      contentType: 'application/json',
      headers: { Authorization: 'Bearer ' + token, Accept: 'application/vnd.github+json' },
      payload: JSON.stringify({ ref: 'main', inputs: { fecha: p.fecha, modo: modo, segundos: '180' } }),
      muteHttpExceptions: true,
    });
    if (r.getResponseCode() !== 204) {
      var detalle = '';
      try { detalle = JSON.parse(r.getContentText()).message || ''; } catch (x) {}
      var ayuda = r.getResponseCode() === 403 || r.getResponseCode() === 404
        ? ' Revisá que el token tenga acceso al repo lotoros y el permiso Actions en "Read and write".' : '';
      return json_({ ok: false, error: 'GitHub respondió ' + r.getResponseCode() + (detalle ? ' (' + detalle + ')' : '') + '.' + ayuda });
    }
    console.log('Corrida pedida por ' + email + ' para ' + p.fecha + ' (' + modo + ')');
    return json_({ ok: true });
  } catch (err) {
    return json_({ ok: false, error: String(err) });
  }
}

function emailHabilitado_(idToken) {
  if (!idToken) return null;
  var partes = String(idToken).split('.');
  if (partes.length !== 3) return null;
  var datos = JSON.parse(Utilities.newBlob(Utilities.base64DecodeWebSafe(partes[1])).getDataAsString());
  if (!datos.email || !datos.email_verified) return null;
  var url = 'https://firestore.googleapis.com/v1/projects/' + PROYECTO +
    '/databases/(default)/documents/usuarios/' + encodeURIComponent(datos.email);
  var r = UrlFetchApp.fetch(url, { headers: { Authorization: 'Bearer ' + idToken }, muteHttpExceptions: true });
  return r.getResponseCode() === 200 ? datos.email : null;
}

function json_(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}

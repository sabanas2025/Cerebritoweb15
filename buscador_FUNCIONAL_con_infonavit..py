# app.py
from flask import Flask, render_template_string, request, jsonify
import sqlite3
import os

app = Flask(__name__)

# --- CONFIG ---
DB_FILE = "infonavit.db"    # pon aquí tu archivo .db (misma carpeta idealmente)
TABLE_NAME = "personas"     # asegúrate que este nombre exista en tu DB
MAX_RESULTS = 100
MAX_INPUT_LENGTH = 200      # evita inputs excesivamente largos

# --- Helpers ---
def get_columns():
    """Devuelve la lista de columnas de la tabla (en el orden que SQLite devuelve)."""
    if not os.path.exists(DB_FILE):
        return []
    conn = sqlite3.connect(DB_FILE)
    try:
        cursor = conn.execute(f"PRAGMA table_info({TABLE_NAME})")
        cols = [col[1] for col in cursor.fetchall()]
    finally:
        conn.close()
    return cols


def search(filters):
    """Busca en la tabla usando los filtros proporcionados.
       Solo permite columnas que realmente existen (protección básica)."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    try:
        allowed = get_columns()
        query = f"SELECT * FROM {TABLE_NAME} WHERE 1=1"
        params = []

        for col, val in (filters or {}).items():
            if not val:
                continue
            if col not in allowed:
                # Ignorar columnas que no existan
                continue
            # truncar valor para evitar abusos
            v = str(val).strip()[:MAX_INPUT_LENGTH]
            # asegurar comillas dobles internas si las hubiera en el nombre de columna
            col_quoted = '"' + col.replace('"', '""') + '"'
            # LIKE que empieza con, case-insensitive
            query += f" AND {col_quoted} LIKE ? COLLATE NOCASE"
            params.append(v + "%")

        query += f" LIMIT {MAX_RESULTS}"
        cursor = conn.execute(query, params)
        rows = cursor.fetchall()
        return rows
    finally:
        conn.close()

# --- HTML template (mejor diseño en grid) ---
html_template = """
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Buscador SQLite</title>
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <style>
    :root{
      --cols: 3; /* número de columnas por defecto (puedes cambiar desde el select) */
      --gap: 12px;
      --input-height: 38px;
      --card-bg: #ffffff;
      --accent: linear-gradient(90deg,#4b6cb7,#182848);
    }
    html,body{height:100%;}
    body { font-family: Inter, Roboto, Arial, sans-serif; margin: 12px; background: #f5f7fb; color: #222; }

    /* header */
    .hero{display:flex;align-items:center;gap:12px;padding:14px;border-radius:10px;background:var(--accent);color:#fff;margin-bottom:14px}
    .logo{width:56px;height:56px;flex:0 0 56px;border-radius:8px;background:#fff;padding:6px;display:flex;align-items:center;justify-content:center}
    .logo svg{width:100%;height:100%}
    .title{font-size:18px;font-weight:700}
    .subtitle{font-size:13px;opacity:0.95}

    /* control row */
    .controls{display:flex;gap:8px;align-items:center;margin:10px 0 18px}
    .controls select, .controls button{height:34px;padding:6px 10px;border-radius:8px;border:1px solid #ddd;background:#fff}

    /* grid de inputs */
    #inputs{display:grid;grid-template-columns:repeat(var(--cols), 1fr);gap:var(--gap);align-items:start}
    .field{background:var(--card-bg);padding:10px;border-radius:8px;border:1px solid #e6e9ef;box-shadow:0 1px 2px rgba(20,20,40,0.03)}
    .field label{display:block;font-size:12px;color:#333;margin-bottom:6px}
    .field input{width:100%;height:var(--input-height);padding:8px;border-radius:6px;border:1px solid #cfd6e3}

    /* responsive: 2 columnas en anchos medianos, 1 columna en móviles */
    @media (max-width:1000px){:root{--cols:2}}
    @media (max-width:640px){:root{--cols:1}}

    /* tabla */
    table{width:100%;border-collapse:collapse;margin-top:10px;background:#fff;border-radius:8px;overflow:hidden}
    thead th{position:sticky;top:0;background:#f0f4f8;padding:10px;text-align:left;border-bottom:1px solid #e6e9ef}
    td, th{padding:8px 10px;border-bottom:1px solid #eee;font-size:13px}
    tbody tr:hover{background:#fbfdff}
    .table-wrap{max-height:480px;overflow:auto;border-radius:8px}

    .info{margin-top:6px;font-size:13px;color:#444}

    .small{font-size:12px;color:#666}
  </style>
</head>
<body>
  <div class="hero">
    <div class="logo" aria-hidden="true">
      <!-- SVG simple embebido como "logo" -->
      <svg viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="logo">
        <rect x="8" y="8" width="48" height="48" rx="8" fill="#4b6cb7"/>
        <path d="M20 38 L28 26 L36 34 L44 18" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>
    </div>
    <div>
      <div class="title">Buscador en "{{ table_name }}"</div>
      <div class="subtitle small">Resultados limitados a {{ max_results }} — escribe para filtrar (búsqueda que empieza con)</div>
    </div>
  </div>

  <div class="controls">
    <label class="small">Columnas de inputs:</label>
    <select id="colsSelect" aria-label="Seleccionar número de columnas">
      <option value="2">2</option>
      <option value="3" selected>3</option>
    </select>

    <button id="btnBuscar" title="Buscar ahora">Buscar</button>
    <button id="btnClear" title="Limpiar filtros">Limpiar</button>

    <div style="flex:1"></div>
    <div class="small">Disponible localmente</div>
  </div>

  <form onsubmit="return false;">
    <div id="inputs"></div>
  </form>

  <div id="info" class="info"></div>
  <div class="table-wrap" id="tableWrap">
    <table id="resultados" aria-live="polite"></table>
  </div>

<script>
  // Fields pasados desde Flask como JSON (name=col, id=id)
  const fields = {{ fields|tojson }};
  const maxResults = {{ max_results }};

  // Debounce para evitar muchas peticiones.
  function debounce(fn, wait){
    let t; return function(...args){ clearTimeout(t); t = setTimeout(()=>fn.apply(this,args), wait); };
  }

  function escapeHTML(str){
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g,"&amp;")
      .replace(/</g,"&lt;")
      .replace(/>/g,"&gt;")
      .replace(/\"/g,"&quot;")
      .replace(/'/g,"&#39;");
  }

  function buildInputs(){
    const container = document.getElementById('inputs');
    container.innerHTML = '';
    fields.forEach(f=>{
      const wrap = document.createElement('div');
      wrap.className = 'field';

      const label = document.createElement('label');
      label.textContent = f.col;
      label.setAttribute('for', f.id);

      const input = document.createElement('input');
      input.type = 'text';
      input.id = f.id;
      input.setAttribute('data-col', f.col);
      input.placeholder = 'Buscar por ' + f.col;
      // busqueda en vivo con debounce
      input.addEventListener('input', debounce(buscar, 450));

      wrap.appendChild(label);
      wrap.appendChild(input);
      container.appendChild(wrap);
    });
  }

  async function buscar(){
    let params = {};
    fields.forEach(f=>{
      const val = document.getElementById(f.id).value;
      params[f.col] = val;
    });

    try {
      document.getElementById('info').textContent = 'Buscando...';
      const res = await fetch('/buscar', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(params)
      });
      const data = await res.json();

      // construir tabla
      let html = '<thead><tr>';
      fields.forEach(f => { html += '<th>' + escapeHTML(f.col) + '</th>'; });
      html += '</tr></thead><tbody>';

      if (!data.length) {
        document.getElementById('info').textContent = 'No se encontraron resultados.';
        document.getElementById('resultados').innerHTML = html + '</tbody>';
        return;
      } else {
        document.getElementById('info').textContent = data.length + ' resultados (máx. ' + maxResults + ')';
      }

      data.forEach(row => {
        html += '<tr>';
        fields.forEach(f => {
          let val = row[f.col];
          html += '<td>' + escapeHTML(val ?? '') + '</td>';
        });
        html += '</tr>';
      });

      html += '</tbody>';
      document.getElementById('resultados').innerHTML = html;

    } catch (err) {
      document.getElementById('info').textContent = 'Error en la búsqueda: ' + err;
    }
  }

  function clearAll(){
    fields.forEach(f=> document.getElementById(f.id).value = '');
    buscar();
  }

  // cambiar número de columnas desde el select
  function setCols(n){
    document.documentElement.style.setProperty('--cols', n);
  }

  // iniciar página
  buildInputs();

  // eventos de controles
  document.getElementById('colsSelect').addEventListener('change', function(e){ setCols(e.target.value); });
  document.getElementById('btnBuscar').addEventListener('click', buscar);
  document.getElementById('btnClear').addEventListener('click', clearAll);

  // opcional: disparar búsqueda inicial vacía para mostrar las primeras filas
  // buscar();
</script>
</body>
</html>
"""

# --- Rutas ---
@app.route("/")
def index():
    columnas = get_columns()
    # crear lista de fields con ids seguras (c0, c1, ...)
    fields = [{"col": col, "id": f"c{i}"} for i, col in enumerate(columnas)]
    return render_template_string(html_template, fields=fields, table_name=TABLE_NAME, max_results=MAX_RESULTS)

@app.route("/buscar", methods=["POST"])
def buscar_route():
    filtros = request.get_json() or {}
    resultados = search(filtros)
    # convertir sqlite3.Row a dict normal
    return jsonify([dict(r) for r in resultados])

if __name__ == "__main__":
    # modo dev: cambia debug=False en producción
    app.run(debug=True, host="127.0.0.1", port=5000)

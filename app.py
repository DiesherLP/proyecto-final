from flask import Flask, render_template, request, redirect, url_for, flash, make_response, session
import sqlite3
import csv
import io
from functools import wraps 

# --- CONFIGURACIÓN INICIAL ---
app = Flask(__name__)
app.secret_key = 'tu_clave_secreta_aqui_para_seguridad' 
# -----------------------------

# --- FUNCIONES AUXILIARES DE BASE DE DATOS ---

def get_conn():
    c = sqlite3.connect('demo.db') 
    c.row_factory = sqlite3.Row
    return c

def init_db():
    with get_conn() as c:
        # Tabla principal 'susceptible' con la columna 'anio'
        c.execute('''CREATE TABLE IF NOT EXISTS susceptible (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre_nino TEXT,
            fecha_nacimiento TEXT, 
            nombre_madre TEXT, 
            comunidad TEXT,
            vacuna_pendiente TEXT,
            anio TEXT NOT NULL DEFAULT '2025'
        )''')
        
        # Tabla de metadatos (información del período)
        c.execute('''CREATE TABLE IF NOT EXISTS metadatos_tablas (
            anio TEXT PRIMARY KEY,
            responsable TEXT DEFAULT 'PENDIENTE',
            municipio TEXT DEFAULT 'PENDIENTE',
            mes TEXT DEFAULT 'PENDIENTE',
            puesto_salud TEXT DEFAULT 'PENDIENTE'
        )''')

# --- DECORADOR DE SEGURIDAD (Login Required) ---

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'logged_in' not in session or not session['logged_in']:
            flash('Debes iniciar sesión para acceder a esta página.', 'warning')
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

# --- RUTAS DE AUTENTICACIÓN ---

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        usuario = request.form['usuario']
        contrasena = request.form['contrasena']
        
        # Credenciales Fijas (admin/admin1234)
        if usuario == 'admin' and contrasena == 'admin1234':
            session['logged_in'] = True
            session['username'] = 'admin'
            flash('Inicio de sesión exitoso', 'success')
            return redirect(url_for('seleccion_tabla')) 
        else:
            flash('Usuario o contraseña incorrectos', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    session.pop('username', None)
    session.pop('tabla_actual', None) 
    flash('Sesión cerrada', 'info')
    return redirect(url_for('login'))

# --- RUTA DE SELECCIÓN DE PERÍODO/AÑO ---

@app.route('/seleccion', methods=['GET', 'POST'])
@login_required 
def seleccion_tabla():
    with get_conn() as c:
        tablas = c.execute('SELECT anio, responsable, municipio, mes, puesto_salud FROM metadatos_tablas ORDER BY anio DESC').fetchall()
    
    if request.method == 'POST':
        anio_seleccionado = request.form['anio_seleccionado']
        
        with get_conn() as c:
            meta = c.execute('SELECT * FROM metadatos_tablas WHERE anio=?', (anio_seleccionado,)).fetchone()
            if meta is None:
                c.execute('INSERT INTO metadatos_tablas (anio) VALUES (?)', (anio_seleccionado,))
            
            session['tabla_actual'] = anio_seleccionado 
            
            return redirect(url_for('home'))

    return render_template('seleccion.html', tablas=tablas)

# --- RUTA DE EDICIÓN DE METADATOS ---

@app.route('/editar_metadatos', methods=['GET', 'POST'])
@login_required
def editar_metadatos():
    if 'tabla_actual' not in session: 
        flash('Debes seleccionar un año de trabajo primero.', 'warning')
        return redirect(url_for('seleccion_tabla'))
    anio_actual = session['tabla_actual']

    with get_conn() as c:
        metadatos = c.execute('SELECT * FROM metadatos_tablas WHERE anio=?', (anio_actual,)).fetchone()
    
    if request.method == 'POST':
        responsable = request.form['responsable']
        municipio = request.form['municipio']
        mes = request.form['mes']
        puesto_salud = request.form['puesto_salud']

        with get_conn() as c:
            sql = 'UPDATE metadatos_tablas SET responsable=?, municipio=?, mes=?, puesto_salud=? WHERE anio=?'
            c.execute(sql, (responsable, municipio, mes, puesto_salud, anio_actual))
        
        flash(f'Metadatos para el año {anio_actual} actualizados', 'info')
        return redirect(url_for('home'))
        
    return render_template('editar_metadatos.html', metadatos=metadatos)


# --- RUTAS CRUD PRINCIPALES ---

@app.route('/')
@login_required 
def home():
    if 'tabla_actual' not in session: return redirect(url_for('seleccion_tabla'))
    
    anio_actual = session['tabla_actual'] 
    busqueda = request.args.get('q') 
    
    with get_conn() as c:
        metadatos = c.execute('SELECT * FROM metadatos_tablas WHERE anio=?', (anio_actual,)).fetchone()
        
        # CONSULTA DE DATOS (FILTRA POR ANIO_ACTUAL)
        if busqueda:
            query = """
                SELECT id, nombre_nino, fecha_nacimiento, nombre_madre, comunidad, vacuna_pendiente 
                FROM susceptible 
                WHERE anio=? AND (nombre_nino LIKE ? OR comunidad LIKE ?)
            """
            param = (anio_actual, '%' + busqueda + '%', '%' + busqueda + '%')
            data = c.execute(query, param).fetchall()
        else:
            query = 'SELECT id,nombre_nino,fecha_nacimiento,nombre_madre,comunidad,vacuna_pendiente FROM susceptible WHERE anio=?'
            data = c.execute(query, (anio_actual,)).fetchall()

        # CONSULTAS DE CONTADORES (FILTRAN POR AÑO)
        total_registros = c.execute('SELECT COUNT(id) FROM susceptible WHERE anio=?', (anio_actual,)).fetchone()[0]
        
        # 🌟 MODIFICACIÓN: Excluye 'NINGUNA' para el contador 🌟
        total_pendientes = c.execute("""
            SELECT COUNT(id) 
            FROM susceptible 
            WHERE anio=? 
              AND vacuna_pendiente IS NOT NULL 
              AND vacuna_pendiente != '' 
              AND vacuna_pendiente != 'NINGUNA' 
        """, (anio_actual,)).fetchone()[0]
            
    return render_template('index.html', 
        est=data, 
        metadatos=metadatos, 
        total_registros=total_registros, 
        total_pendientes=total_pendientes 
    )

# CREATE
@app.route('/crear', methods=['POST', 'GET'])
@login_required
def crear():
    if 'tabla_actual' not in session: return redirect(url_for('seleccion_tabla'))
    anio_actual = session['tabla_actual']
    
    if request.method == 'POST':
        nn = request.form['nombre_nino']
        fn = request.form['fecha_nacimiento']
        nm = request.form['nombre_madre']
        com = request.form['comunidad']
        vp = request.form['vacuna_pendiente']
        
        with get_conn() as c:
            sql = 'INSERT INTO susceptible(nombre_nino,fecha_nacimiento,nombre_madre,comunidad,vacuna_pendiente, anio) VALUES(?,?,?,?,?,?)'
            c.execute(sql, (nn, fn, nm, com, vp, anio_actual))
            
        flash('Susceptible registrado','success')
        return redirect(url_for('home'))
        
    return render_template('crear.html')

# READ - DETALLES
@app.route('/detalles/<int:id>')
@login_required
def detalles(id):
    anio_actual = session.get('tabla_actual')
    if not anio_actual: return redirect(url_for('seleccion_tabla'))
    
    with get_conn() as c:
        est = c.execute('SELECT id,nombre_nino,fecha_nacimiento,nombre_madre,comunidad,vacuna_pendiente FROM susceptible WHERE id=? AND anio=?',(id, anio_actual)).fetchone()
    
    if est is None:
        flash('Registro no encontrado o no pertenece al año actual', 'danger')
        return redirect(url_for('home'))
    return render_template('detalles.html', est=est)


# UPDATE
@app.route('/editar/<int:id>', methods=['POST', 'GET'])
@login_required
def editar(id):
    anio_actual = session.get('tabla_actual')
    if not anio_actual: return redirect(url_for('seleccion_tabla'))
    
    with get_conn() as c:
        est = c.execute('SELECT id,nombre_nino,fecha_nacimiento,nombre_madre,comunidad,vacuna_pendiente FROM susceptible WHERE id=? AND anio=?',(id, anio_actual)).fetchone()
        
    if est is None:
        flash('Registro no encontrado', 'danger')
        return redirect(url_for('home'))
        
    if request.method == 'POST':
        nn = request.form['nombre_nino']
        fn = request.form['fecha_nacimiento']
        nm = request.form['nombre_madre']
        com = request.form['comunidad']
        vp = request.form['vacuna_pendiente']
        
        with get_conn() as c:
            sql = 'UPDATE susceptible SET nombre_nino=?, fecha_nacimiento=?, nombre_madre=?, comunidad=?, vacuna_pendiente=? WHERE id=? AND anio=?'
            c.execute(sql, (nn, fn, nm, com, vp, id, anio_actual))
        
        flash('Registro actualizado','info') 
        return redirect(url_for('home'))
        
    return render_template('editar.html', est=est)

# DELETE
@app.route('/eliminar/<int:id>', methods=['POST', 'GET'])
@login_required
def eliminar(id):
    anio_actual = session.get('tabla_actual')
    if not anio_actual: return redirect(url_for('seleccion_tabla'))
    
    if request.method == 'POST':
        with get_conn() as c:
            c.execute('DELETE FROM susceptible WHERE id=? AND anio=?',(id, anio_actual))
        flash('Eliminado','danger'); 
        return redirect(url_for('home'))
        
    with get_conn() as c:
        est = c.execute('SELECT id,nombre_nino,nombre_madre FROM susceptible WHERE id=? AND anio=?',(id, anio_actual)).fetchone()
    
    if est is None:
        flash('Registro no encontrado', 'danger')
        return redirect(url_for('home'))
        
    return render_template('eliminar.html', est=est)

# EXPORTACIÓN A CSV
@app.route('/exportar_csv', methods=['GET'])
@login_required
def exportar_csv():
    if 'tabla_actual' not in session: return redirect(url_for('seleccion_tabla'))
    anio_actual = session['tabla_actual']
    
    busqueda = request.args.get('q') 
    
    with get_conn() as c:
        if busqueda:
            query = """
                SELECT id, nombre_nino, fecha_nacimiento, nombre_madre, comunidad, vacuna_pendiente 
                FROM susceptible 
                WHERE anio=? AND (nombre_nino LIKE ? OR comunidad LIKE ?)
            """
            param = (anio_actual, '%' + busqueda + '%', '%' + busqueda + '%')
            data = c.execute(query, param).fetchall()
        else:
            query = 'SELECT id,nombre_nino,fecha_nacimiento,nombre_madre,comunidad,vacuna_pendiente FROM susceptible WHERE anio=?'
            data = c.execute(query, (anio_actual,)).fetchall()

    si = io.StringIO()
    cw = csv.writer(si)

    headers = ['ID', 'Nombre del niño', 'Fecha de nacimiento', 'Nombre de la madre', 'Comunidad', 'Vacuna pendiente']
    cw.writerow(headers)
    cw.writerows(data)
    
    response = make_response(si.getvalue())
    response.headers['Content-Disposition'] = f'attachment; filename=susceptibles_{anio_actual}.csv'
    response.headers['Content-type'] = 'text/csv'
    return response


# --- EJECUCIÓN ---
if __name__ == '__main__':
    init_db()
    app.run(debug=True)
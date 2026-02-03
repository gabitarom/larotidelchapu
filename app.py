from flask import Flask, render_template, request, redirect, url_for, session, send_file
from datetime import datetime
import pandas as pd
import sqlite3
import os
import re

app = Flask(__name__)
app.secret_key = 'chapu_clave_maestra_2026'

DB_PATH = '/home/alodelchapu/alodelchapu.db'

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    conn.execute('CREATE TABLE IF NOT EXISTS productos (id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT, precio REAL, descripcion TEXT, stock INTEGER DEFAULT 99)')
    cursor = conn.execute("PRAGMA table_info(productos)")
    columnas = [column[1] for column in cursor.fetchall()]
    if 'stock' not in columnas:
        conn.execute('ALTER TABLE productos ADD COLUMN stock INTEGER DEFAULT 99')
    conn.execute('''CREATE TABLE IF NOT EXISTS ventas (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, cliente TEXT, 
                    tipo TEXT, direccion TEXT, pago TEXT, horario TEXT, total REAL, detalle TEXT)''')
    conn.execute('CREATE TABLE IF NOT EXISTS gastos (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, motivo TEXT, monto REAL)')
    conn.commit()
    conn.close()

init_db()

config_negocio = {'costo_delivery': 2000, 'abierto': True}
ADMIN_PASSWORD = "chapu_admin_2024"

def descontar_stock(detalle):
    conn = get_db_connection()
    productos_db = conn.execute('SELECT nombre FROM productos').fetchall()
    for prod in productos_db:
        nombre = prod['nombre']
        if nombre in detalle:
            match = re.search(rf'(\d+)\s*x\s*{re.escape(nombre)}', detalle)
            cantidad = int(match.group(1)) if match else 0
            if cantidad > 0:
                conn.execute('UPDATE productos SET stock = MAX(0, stock - ?) WHERE nombre = ?', (cantidad, nombre))
    conn.commit()
    conn.close()

@app.route('/')
def home():
    conn = get_db_connection()
    productos = conn.execute('SELECT * FROM productos').fetchall()
    hoy = datetime.now().strftime('%Y-%m-%d')
    conteo_rows = conn.execute('SELECT horario, COUNT(*) as cant FROM ventas WHERE fecha = ? GROUP BY horario', (hoy,)).fetchall()
    conteo = {r['horario']: r['cant'] for r in conteo_rows}
    conn.close()
    return render_template('index.html', productos=productos, conteo=conteo, delivery_precio=config_negocio['costo_delivery'], esta_abierto=config_negocio['abierto'])

@app.route('/enviar_pedido', methods=['POST'])
def enviar_pedido():
    try:
        detalle = request.form.get('detalle_oculto')
        descontar_stock(detalle)
        conn = get_db_connection()
        conn.execute('''INSERT INTO ventas (fecha, cliente, tipo, direccion, pago, horario, total, detalle) 
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                     (datetime.now().strftime('%Y-%m-%d'), request.form.get('nombre'), request.form.get('tipoEntrega'),
                      request.form.get('direccion'), request.form.get('pago'), request.form.get('horario'),
                      float(request.form.get('total_oculto', 0)), detalle))
        conn.commit(); conn.close()
        return "OK", 200
    except Exception as e: return str(e), 500

@app.route('/venta_manual', methods=['POST'])
def venta_manual():
    if not session.get('admin'): return redirect(url_for('login'))
    detalle = request.form.get('detalle_manual')
    descontar_stock(detalle)
    tipo = request.form.get('tipo_manual')
    conn = get_db_connection()
    conn.execute('''INSERT INTO ventas (fecha, cliente, tipo, direccion, pago, horario, total, detalle) 
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                 (datetime.now().strftime('%Y-%m-%d'), request.form.get('nombre_manual').upper() + (" (ENVÍO)" if tipo == 'Delivery' else " (LOCAL)"),
                  tipo, request.form.get('direccion_manual') if tipo == 'Delivery' else 'N/A',
                  request.form.get('pago_manual'), datetime.now().strftime("%H:%M"),
                  float(request.form.get('total_manual', 0)), detalle))
    conn.commit(); conn.close()
    return redirect(url_for('admin'))

@app.route('/agregar_producto', methods=['POST'])
def agregar_producto():
    if not session.get('admin'): return redirect(url_for('login'))
    conn = get_db_connection()
    conn.execute('INSERT INTO productos (nombre, precio, descripcion, stock) VALUES (?, ?, ?, ?)', 
                 (request.form.get('nombre'), float(request.form.get('precio')), request.form.get('descripcion'), request.form.get('stock', 99)))
    conn.commit(); conn.close()
    return redirect(url_for('admin'))

@app.route('/actualizar_stock', methods=['POST'])
def actualizar_stock():
    if not session.get('admin'): return redirect(url_for('login'))
    conn = get_db_connection()
    conn.execute('UPDATE productos SET stock = ? WHERE id = ?', (request.form.get('stock'), request.form.get('id')))
    conn.commit(); conn.close()
    return redirect(url_for('admin'))

@app.route('/admin')
def admin():
    if not session.get('admin'): return redirect(url_for('login'))
    conn = get_db_connection()
    hoy = datetime.now().strftime('%Y-%m-%d'); mes = datetime.now().strftime('%Y-%m')
    pedidos = conn.execute('SELECT * FROM ventas WHERE fecha = ? ORDER BY id DESC', (hoy,)).fetchall()
    productos = conn.execute('SELECT * FROM productos').fetchall()
    egresos = conn.execute('SELECT * FROM gastos WHERE fecha = ?', (hoy,)).fetchall()
    efe = conn.execute("SELECT SUM(total) FROM ventas WHERE fecha = ? AND pago = 'Efectivo'", (hoy,)).fetchone()[0] or 0
    tra = conn.execute("SELECT SUM(total) FROM ventas WHERE fecha = ? AND pago = 'Transferencia'", (hoy,)).fetchone()[0] or 0
    g_hoy = conn.execute("SELECT SUM(monto) FROM gastos WHERE fecha = ?", (hoy,)).fetchone()[0] or 0
    v_mes = conn.execute("SELECT SUM(total) FROM ventas WHERE fecha LIKE ?", (mes + '%',)).fetchone()[0] or 0
    g_mes = conn.execute("SELECT SUM(monto) FROM gastos WHERE fecha LIKE ?", (mes + '%',)).fetchone()[0] or 0
    ranking = []
    for p_info in productos:
        cant = conn.execute("SELECT COUNT(*) FROM ventas WHERE detalle LIKE ? AND fecha LIKE ?", ('%'+p_info['nombre']+'%', mes + '%')).fetchone()[0]
        if cant > 0: ranking.append({'nombre': p_info['nombre'], 'cantidad': cant})
    ranking = sorted(ranking, key=lambda x: x['cantidad'], reverse=True)[:5]
    conn.close()
    return render_template('admin.html', pedidos=pedidos, productos=productos, egresos=egresos, efectivo=efe, transferencia=tra, total_ventas=(efe+tra), total_egresos=g_hoy, caja_neta=(efe+tra-g_hoy), costo_delivery=config_negocio['costo_delivery'], esta_abierto=config_negocio['abierto'], ventas_mes=v_mes, gastos_mes=g_mes, neto_mes=(v_mes-g_mes), ranking=ranking)

@app.route('/registrar_egreso', methods=['POST'])
def registrar_egreso():
    conn = get_db_connection()
    conn.execute('INSERT INTO gastos (fecha, motivo, monto) VALUES (?, ?, ?)', (datetime.now().strftime('%Y-%m-%d'), request.form.get('motivo'), float(request.form.get('monto'))))
    conn.commit(); conn.close(); return redirect(url_for('admin'))

@app.route('/actualizar_delivery', methods=['POST'])
def actualizar_delivery():
    config_negocio['costo_delivery'] = float(request.form.get('nuevo_precio', 2000)); return redirect(url_for('admin'))

@app.route('/eliminar_producto/<int:pid>')
def eliminar_producto(pid):
    conn = get_db_connection(); conn.execute('DELETE FROM productos WHERE id = ?', (pid,)); conn.commit(); conn.close(); return redirect(url_for('admin'))

@app.route('/exportar')
def exportar():
    conn = get_db_connection(); df_v = pd.read_sql_query("SELECT * FROM ventas", conn); df_g = pd.read_sql_query("SELECT * FROM gastos", conn); conn.close()
    ruta = "/home/alodelchapu/resumen_total.xlsx"
    with pd.ExcelWriter(ruta, engine='openpyxl') as writer:
        df_v.to_excel(writer, sheet_name='Ventas', index=False); df_g.to_excel(writer, sheet_name='Gastos', index=False)
    return send_file(ruta, as_attachment=True)

@app.route('/imprimir/<int:pedido_id>')
def imprimir_ticket_unico(pedido_id):
    conn = get_db_connection(); p = conn.execute('SELECT * FROM ventas WHERE id = ?', (pedido_id,)).fetchone(); conn.close(); return render_template('ticket_unico.html', p=p)

@app.route('/toggle_local', methods=['POST'])
def toggle_local():
    config_negocio['abierto'] = not config_negocio['abierto']; return redirect(url_for('admin'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST' and request.form.get('password') == ADMIN_PASSWORD: session['admin'] = True; return redirect(url_for('admin'))
    return render_template('login.html')

@app.route('/logout')
def logout(): session.pop('admin', None); return redirect(url_for('login'))

@app.route('/api/check_pedidos')
def check_pedidos():
    conn = get_db_connection(); count = conn.execute('SELECT COUNT(*) FROM ventas WHERE fecha = ?', (datetime.now().strftime('%Y-%m-%d'),)).fetchone()[0]; conn.close()
    return {"cantidad": count}

if __name__ == '__main__': app.run()
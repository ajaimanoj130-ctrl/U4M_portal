
from corporate import NAV, HOME, PAGES
# Public navigation always enters the student-facing login.
NAV=NAV.replace('href="/portal"','href="/student-login"') if isinstance(NAV,str) else NAV
HOME=HOME.replace('href="/portal"','href="/student-login"')
PAGES={k:v.replace('href="/portal"','href="/student-login"') for k,v in PAGES.items()}
import os, sqlite3, secrets, hashlib, hmac, html, urllib.parse, csv, io, re, urllib.request, base64, json
from wsgiref.simple_server import make_server
from http.cookies import SimpleCookie
from pathlib import Path
DB=os.getenv("DB_PATH","u4m.sqlite3")
def db():
    c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
def hashpw(p,s=None):
    s=s or secrets.token_hex(16)
    return s+":"+hashlib.pbkdf2_hmac("sha256",p.encode(),s.encode(),200000).hex()
def verify(p,h):
    return hmac.compare_digest(hashpw(p,h.split(":")[0]),h)
def init():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS schools(id INTEGER PRIMARY KEY,name TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,school INTEGER,role TEXT,login TEXT,pw TEXT,UNIQUE(school,login));
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,school INTEGER,name TEXT,price INTEGER,stock INTEGER);
        CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY,user INTEGER,school INTEGER,product INTEGER,size TEXT,qty INTEGER,total INTEGER,status TEXT DEFAULT 'Pending');
        CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY,user INTEGER,school INTEGER,message TEXT,status TEXT DEFAULT 'Open');
        CREATE TABLE IF NOT EXISTS student_profiles(user INTEGER PRIMARY KEY REFERENCES users(id), display_name TEXT NOT NULL, class_name TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS shipment_details(order_id INTEGER PRIMARY KEY, carrier TEXT NOT NULL, tracking TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS payment_receipts(order_id INTEGER PRIMARY KEY, reference TEXT UNIQUE NOT NULL, amount INTEGER NOT NULL, recorded_by INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS cart_items(user INTEGER NOT NULL, product INTEGER NOT NULL, size TEXT NOT NULL, qty INTEGER NOT NULL, PRIMARY KEY(user,product,size));
        CREATE TABLE IF NOT EXISTS student_phones(user INTEGER PRIMARY KEY REFERENCES users(id), phone TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS otp_limits(key TEXT PRIMARY KEY, window INTEGER NOT NULL, attempts INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS student_sizes(user INTEGER NOT NULL REFERENCES users(id), product INTEGER NOT NULL REFERENCES products(id), size TEXT NOT NULL, PRIMARY KEY(user,product));
        CREATE TABLE IF NOT EXISTS enquiries(id INTEGER PRIMARY KEY, created INTEGER NOT NULL, company TEXT NOT NULL, contact TEXT NOT NULL, email TEXT NOT NULL, phone TEXT NOT NULL, address TEXT NOT NULL, industry TEXT NOT NULL, employees INTEGER NOT NULL, solutions TEXT NOT NULL, fabric TEXT NOT NULL, message TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user INTEGER,csrf TEXT,expires INTEGER);
        """)
        password=os.getenv("ADMIN_PASSWORD")
        if password:
            admin=c.execute("SELECT id,role,pw FROM users WHERE school=0 AND login='admin'").fetchone()
            if not admin:
                c.execute("INSERT INTO users(school,role,login,pw) VALUES(0,'admin','admin',?)",(hashpw(password),))
            elif admin['role']=='admin' and not verify(password,admin['pw']):
                c.execute("UPDATE users SET pw=? WHERE id=?",(hashpw(password),admin['id']))
                c.execute("DELETE FROM sessions WHERE user=?",(admin['id'],))
        admin_check=c.execute("SELECT role,pw FROM users WHERE school=0 AND login='admin'").fetchone()
        print("Admin startup diagnostic: configured=%s account_exists=%s role_valid=%s password_synced=%s" % (bool(password),bool(admin_check),bool(admin_check and admin_check['role']=='admin'),bool(password and admin_check and verify(password,admin_check['pw']))),flush=True)
        if os.getenv("DEMO_MODE")=="1":
            c.execute("INSERT OR IGNORE INTO schools VALUES(1,'Demo Academy')")
            for role,login,pw in [('student','ST100','student123'),('school','school','school123')]:
                c.execute("INSERT OR IGNORE INTO users(school,role,login,pw) VALUES(1,?,?,?)",(role,login,hashpw(pw)))
            if not c.execute("SELECT 1 FROM products WHERE school=1").fetchone():
                c.execute("INSERT INTO products(school,name,price,stock) VALUES(1,'School shirt',450,100),(1,'School trousers',550,100)")
def phone_number(value):
    p=re.sub(r'[\s()-]','',value)
    if re.fullmatch(r'[6-9][0-9]{9}',p): p='+91'+p
    if not re.fullmatch(r'\+[1-9][0-9]{7,14}',p): raise ValueError()
    return p
def otp_call(phone,code=None):
    sid=os.getenv('TWILIO_ACCOUNT_SID'); token=os.getenv('TWILIO_AUTH_TOKEN'); service=os.getenv('TWILIO_VERIFY_SERVICE_SID')
    if not all((sid,token,service)): return False
    endpoint='VerificationCheck' if code is not None else 'Verifications'
    data={'To':phone,**({'Code':code} if code is not None else {'Channel':'sms'})}
    req=urllib.request.Request('https://verify.twilio.com/v2/Services/'+service+'/'+endpoint,data=urllib.parse.urlencode(data).encode(),headers={'Authorization':'Basic '+base64.b64encode((sid+':'+token).encode()).decode()})
    try:
        with urllib.request.urlopen(req,timeout=10) as res: return json.load(res).get('status')==('approved' if code is not None else 'pending')
    except (OSError,ValueError): return False
def e(x): return html.escape(str(x),quote=True)
def inp(n,ph='',typ='text'): return f'<input required name="{n}" type="{typ}" placeholder="{e(ph)}">'
def form(action,body,csrf=''): return f'<form method="post" action="{action}"><input type="hidden" name="csrf" value="{e(csrf)}">{body}<button>Submit</button></form>'
def table(rows,fields):
    return '<div class="scroll"><table><tr>'+''.join('<th>'+e(f.title())+'</th>' for f in fields)+'</tr>'+''.join('<tr>'+''.join('<td>'+e(r[f])+'</td>' for f in fields)+'</tr>' for r in rows)+'</table></div>'
def page(body):
    return ('<!doctype html><html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>U4M | Uniforms that care</title><link rel="stylesheet" href="/style.css"><header><a href="/" style="text-decoration:none"><span class="u4m-wordmark" style="color:'+('#fff' if 'home-video' in body else '#111')+';font-size:32px;font-weight:800;letter-spacing:-2px;display:block;background:transparent">U4M</span></a><nav><a href="/">Home</a>'+NAV+'</nav></header><main>'+body+'</main><footer>U4M · Uniforms that care</footer></html>').encode()
def app(env,start):
    import time
    path=env['PATH_INFO']; method=env['REQUEST_METHOD']
    def send(body,status='200 OK',headers=[]):
        start(status,[('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store'),('X-Content-Type-Options','nosniff'),('X-Frame-Options','DENY'),('Referrer-Policy','no-referrer'),('Strict-Transport-Security','max-age=31536000'),('Permissions-Policy','camera=(), microphone=(), geolocation=()')]+headers); return [body]
    def redirect(path='/portal',headers=[]): return send(b'', '303 See Other',[('Location',path)]+headers)
    if path == '/hero.mp4':
        data=(Path(__file__).parent/'16927615_3840_2160_100fps.mp4').read_bytes()
        start('200 OK',[('Content-Type','video/mp4'),('Content-Length',str(len(data))),('Cache-Control','public, max-age=3600')])
        return [data] if method != 'HEAD' else []
    if path in ['/logo.webp','/style.css']:
        return send((Path(__file__).parent/'static'/path[1:]).read_bytes(),headers=[('Content-Type','image/webp' if path.endswith('webp') else 'text/css')])
    cookie=SimpleCookie(); cookie.load(env.get('HTTP_COOKIE','')); token=cookie['sid'].value if 'sid' in cookie else ''
    with db() as c:
        u=c.execute('SELECT users.*,sessions.csrf FROM sessions JOIN users ON users.id=sessions.user WHERE token=? AND expires>?',(token,time.time())).fetchone()
        schools=c.execute('SELECT * FROM schools ORDER BY name').fetchall()
        if method=='POST':
            try:
                length=int(env.get('CONTENT_LENGTH') or 0)
                if length>(3000000 if path=='/student-import' else 16000): raise ValueError()
                d={k:v[0] for k,v in urllib.parse.parse_qs(env['wsgi.input'].read(length).decode(),keep_blank_values=True,max_num_fields=40).items()}
                if path=='/enquiry':
                    if d.get('website'): raise ValueError()
                    fields=[d.get(k,'').strip() for k in ('company','contact','email','phone','address','industry')]
                    if any(not x or len(x)>500 for x in fields) or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',fields[2]): raise ValueError()
                    fields[3]=phone_number(fields[3])
                    employees=int(d['employees'])
                    if not 1<=employees<=10000000 or d.get('consent')!='yes': raise ValueError()
                    solutions=', '.join(label for key,label in [('manufacturing','Uniform manufacturing'),('ordering','Digital ordering'),('inventory','Inventory management'),('tracking','Order tracking'),('distribution','Distribution support')] if d.get(key)=='yes')
                    fabric=d.get('fabric','').strip(); message=d.get('message','').strip()
                    if len(fabric)>500 or len(message)>3000: raise ValueError()
                    window=int(time.time())//900; key='enquiry:'+env.get('REMOTE_ADDR','unknown')
                    c.execute('BEGIN IMMEDIATE')
                    limit=c.execute('SELECT * FROM otp_limits WHERE key=?',(key,)).fetchone()
                    if limit and limit['window']==window and limit['attempts']>=5: return send(page('Too many submissions. Try again later.'),'429 Too Many Requests')
                    c.execute('INSERT INTO otp_limits VALUES(?,?,1) ON CONFLICT(key) DO UPDATE SET attempts=CASE WHEN window=excluded.window THEN attempts+1 ELSE 1 END,window=excluded.window',(key,window))
                    c.execute('INSERT INTO enquiries(created,company,contact,email,phone,address,industry,employees,solutions,fabric,message) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(int(time.time()),*fields,employees,solutions,fabric,message))
                    c.commit()
                    return redirect('/company/enquiry-received')
                if path in ['/otp-start','/otp-check']:
                    target=int(d['school']); login=d['login'].strip(); phone=phone_number(d['phone'])
                    student=c.execute("SELECT users.id FROM users JOIN student_phones ON users.id=student_phones.user WHERE school=? AND login=? AND role='student' AND phone=?",(target,login,phone)).fetchone()
                    now=int(time.time()); window=now//900
                    keys=[path+':phone:'+phone,path+':ip:'+env.get('REMOTE_ADDR','unknown')]
                    for key in keys:
                        limit=c.execute('SELECT * FROM otp_limits WHERE key=?',(key,)).fetchone()
                        if limit and limit['window']==window and limit['attempts']>=5: return send(page('Too many attempts. Try again later.'),'429 Too Many Requests')
                    for key in keys:
                        c.execute('INSERT INTO otp_limits VALUES(?,?,1) ON CONFLICT(key) DO UPDATE SET attempts=CASE WHEN window=excluded.window THEN attempts+1 ELSE 1 END,window=excluded.window',(key,window))
                    c.commit()
                    if path=='/otp-start':
                        if student: otp_call(phone)
                        return send(page('<h1>Verify your phone</h1><p>If your details match, an SMS code will arrive. Contact your institution if it does not.</p>'+form('/otp-check','<input type="hidden" name="school" value="'+e(target)+'"><input type="hidden" name="login" value="'+e(login)+'"><input type="hidden" name="phone" value="'+e(phone)+'">'+inp('code','SMS verification code'))))
                    if not student or not re.fullmatch(r'[0-9]{4,10}',d['code']) or not otp_call(phone,d['code']): return send(page('<p>Verification unsuccessful.</p><a href="/student-login">Try again</a>'),'403 Forbidden')
                    t=secrets.token_urlsafe(32); c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(t,student['id'],secrets.token_hex(24),now+28800))
                    return redirect(headers=[('Set-Cookie',f'sid={t}; Path=/; HttpOnly; SameSite=Lax; Secure')])
                if path=='/login':
                    now=int(time.time()); window=now//900
                    key='staff:'+env.get('REMOTE_ADDR','unknown')+':'+d['login'][:80]
                    c.execute('BEGIN IMMEDIATE')
                    limit=c.execute('SELECT * FROM otp_limits WHERE key=?',(key,)).fetchone()
                    if limit and limit['window']==window and limit['attempts']>=8: return send(page('Too many attempts. Try again later.'),'429 Too Many Requests')
                    c.execute('INSERT INTO otp_limits VALUES(?,?,1) ON CONFLICT(key) DO UPDATE SET attempts=CASE WHEN window=excluded.window THEN attempts+1 ELSE 1 END,window=excluded.window',(key,window))
                    c.commit()
                    a=c.execute('SELECT * FROM users WHERE school=? AND login=?',(int(d['school']),d['login'])).fetchone()
                    if not a or a['role']=='student' or not verify(d['password'],a['pw']):
                        print("Staff login rejected: admin_scope=%s expected_admin_username=%s account_found=%s" % (d['school']=='0',d['login']=='admin',bool(a)),flush=True)
                        return send(page('<h2>Invalid login</h2><a href="/admin-login">Try again</a>'),'403 Forbidden')
                    t=secrets.token_urlsafe(32); c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(t,a['id'],secrets.token_hex(24),int(time.time())+28800))
                    return redirect(headers=[('Set-Cookie',f'sid={t}; Path=/; HttpOnly; SameSite=Lax'+('' if os.getenv('LOCAL_HTTP')=='1' else '; Secure'))])
                if not u or not hmac.compare_digest(d.get('csrf',''),u['csrf']): return send(page('Access denied'),'403 Forbidden')
                role=u['role']; school=u['school']
                if path=='/logout':
                    c.execute('DELETE FROM sessions WHERE token=?',(token,))
                    return redirect(headers=[('Set-Cookie','sid=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax; Secure')])
                elif path=='/cart-remove' and role=='student':
                    c.execute('DELETE FROM cart_items WHERE user=? AND product=? AND size=?',(u['id'],int(d['product']),d['size']))
                elif path=='/checkout' and role=='student':
                    c.execute('BEGIN IMMEDIATE')
                    items=c.execute('SELECT cart_items.*,products.price,products.stock,products.school FROM cart_items JOIN products ON products.id=cart_items.product WHERE cart_items.user=?',(u['id'],)).fetchall()
                    if not items: raise ValueError()
                    for item in items:
                        if item['school']!=school or item['qty']<1: raise ValueError()
                        changed=c.execute('UPDATE products SET stock=stock-? WHERE id=? AND school=? AND stock>=?',(item['qty'],item['product'],school,item['qty'])).rowcount
                        if changed!=1: raise ValueError()
                        c.execute('INSERT INTO orders(user,school,product,size,qty,total) VALUES(?,?,?,?,?,?)',(u['id'],school,item['product'],item['size'],item['qty'],item['qty']*item['price']))
                    c.execute('DELETE FROM cart_items WHERE user=?',(u['id'],))
                elif path=='/order' and role=='student':
                    qty=int(d['qty']); size=d['size']; prod=c.execute('SELECT * FROM products WHERE id=? AND school=?',(int(d['product']),school)).fetchone()
                    if not prod or qty<1 or qty>prod['stock'] or size not in ['XS','S','M','L','XL','XXL']: raise ValueError()
                    c.execute('INSERT INTO cart_items VALUES(?,?,?,?) ON CONFLICT(user,product,size) DO UPDATE SET qty=excluded.qty',(u['id'],prod['id'],size,qty))
                elif path=='/ticket' and role=='student': c.execute('INSERT INTO tickets(user,school,message) VALUES(?,?,?)',(u['id'],school,d['message'][:1000]))
                elif path=='/confirm' and role=='school': c.execute("UPDATE orders SET status='Confirmed' WHERE id=? AND school=? AND status='Pending'",(int(d['id']),school))
                elif path=='/record-payment' and role=='admin':
                    oid=int(d['id']); amount=int(d['amount']); reference=d['reference'].strip()
                    order=c.execute("SELECT * FROM orders WHERE id=? AND status='Pending'",(oid,)).fetchone()
                    if not order or amount!=order['total'] or not reference or len(reference)>120: raise ValueError()
                    c.execute('INSERT INTO payment_receipts VALUES(?,?,?,?)',(oid,reference,amount,u['id']))
                    c.execute("UPDATE orders SET status='Confirmed' WHERE id=?",(oid,))
                elif path=='/shipment' and role=='admin':
                    oid=int(d['id']); carrier=d['carrier'].strip(); tracking=d['tracking'].strip()
                    order=c.execute("SELECT * FROM orders WHERE id=? AND status IN ('Ready','Dispatched')",(oid,)).fetchone()
                    if not order or not carrier or not tracking or len(carrier)>100 or len(tracking)>120: raise ValueError()
                    c.execute('INSERT INTO shipment_details VALUES(?,?,?) ON CONFLICT(order_id) DO UPDATE SET carrier=excluded.carrier,tracking=excluded.tracking',(oid,carrier,tracking))
                    c.execute("UPDATE orders SET status='Dispatched' WHERE id=?",(oid,))
                elif path=='/admin-status' and role=='admin':
                    oid=int(d['id']); new=d['status']
                    order=c.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
                    transitions={'Pending':['Confirmed','Cancelled'],'Confirmed':['In production'],'In production':['Ready'],'Ready':['Dispatched'],'Dispatched':['Delivered']}
                    if not order or new not in transitions.get(order['status'],[]): raise ValueError()
                    if new=='Dispatched' and not c.execute('SELECT 1 FROM shipment_details WHERE order_id=?',(oid,)).fetchone(): raise ValueError()
                    if new=='Cancelled': c.execute('UPDATE products SET stock=stock+? WHERE id=?',(order['qty'],order['product']))
                    c.execute('UPDATE orders SET status=? WHERE id=?',(new,oid))
                elif path=='/product-edit' and role=='admin':
                    pid=int(d['product']); price=int(d['price']); stock=int(d['stock'])
                    if min(price,stock)<0 or not d['name'].strip(): raise ValueError()
                    if not c.execute('UPDATE products SET name=?,price=?,stock=? WHERE id=?',(d['name'].strip()[:120],price,stock,pid)).rowcount: raise ValueError()
                elif path=='/deliver' and role=='admin': c.execute("UPDATE orders SET status='Delivered' WHERE id=? AND status='Confirmed'",(int(d['id']),))
                elif path=='/resolve' and role=='admin': c.execute("UPDATE tickets SET status='Resolved' WHERE id=?",(int(d['id']),))
                elif path=='/school' and role=='admin': c.execute('INSERT INTO schools(name) VALUES(?)',(d['name'],))
                elif path=='/user' and role in ['admin','school']:
                    target=int(d['school']) if role=='admin' else school
                    r=d['role'] if role=='admin' else 'student'
                    if role!='admin' or r!='school' or len(d['password'])<10 or not c.execute('SELECT 1 FROM schools WHERE id=?',(target,)).fetchone(): raise ValueError()
                    c.execute('INSERT INTO users(school,role,login,pw) VALUES(?,?,?,?)',(target,r,d['login'],hashpw(d['password'])))
                elif path=='/student-import' and role in ['admin','school']:
                    target=int(d['school']) if role=='admin' else school
                    if not c.execute('SELECT 1 FROM schools WHERE id=?',(target,)).fetchone(): raise ValueError()
                    reader=csv.DictReader(io.StringIO(d['csv'].lstrip('\ufeff')))
                    if not {'gr_number','name','class','phone'}.issubset(reader.fieldnames or []): raise ValueError()
                    rows=list(reader)
                    if not rows or len(rows)>2000: raise ValueError()
                    seen=set()
                    for row in rows:
                        login=(row['gr_number'] or '').strip()
                        name=(row['name'] or '').strip()
                        phone=phone_number(row['phone'] or '')
                        if not login or len(login)>80 or not name or len(name)>120 or login in seen: raise ValueError()
                        seen.add(login)
                        existing=c.execute('SELECT id,role FROM users WHERE school=? AND login=?',(target,login)).fetchone()
                        if existing:
                            if existing['role']!='student': raise ValueError()
                            uid=existing['id']
                        else:
                            
                            uid=c.execute("INSERT INTO users(school,role,login,pw) VALUES(?,'student',?,?)",(target,login,hashpw(secrets.token_urlsafe(32)))).lastrowid
                        c.execute('DELETE FROM sessions WHERE user=?',(uid,))
                        c.execute('INSERT INTO student_phones VALUES(?,?) ON CONFLICT(user) DO UPDATE SET phone=excluded.phone',(uid,phone))
                        c.execute("INSERT INTO student_profiles(user,display_name,class_name) VALUES(?,?,?) ON CONFLICT(user) DO UPDATE SET display_name=excluded.display_name,class_name=excluded.class_name",(uid,name,(row['class'] or '')[:80]))
                        for key,val in row.items():
                            if key and key.startswith('size_') and val and val.strip():
                                pid=int(key[5:]); size=val.strip()
                                if size not in ['XS','S','M','L','XL','XXL'] or not c.execute('SELECT 1 FROM products WHERE id=? AND school=?',(pid,target)).fetchone(): raise ValueError()
                                c.execute("INSERT INTO student_sizes(user,product,size) VALUES(?,?,?) ON CONFLICT(user,product) DO UPDATE SET size=excluded.size",(uid,pid,size))
                elif path=='/student-profile' and role in ['admin','school']:
                    target=int(d['school']) if role=='admin' else school
                    student=c.execute("SELECT id FROM users WHERE school=? AND login=? AND role='student'",(target,d['login'].strip())).fetchone()
                    if not d['display_name'].strip() or not d['login'].strip() or len(d['login'].strip())>80 or not c.execute('SELECT 1 FROM schools WHERE id=?',(target,)).fetchone(): raise ValueError()
                    if not student:
                        uid=c.execute("INSERT INTO users(school,role,login,pw) VALUES(?,'student',?,?)",(target,d['login'].strip(),hashpw(secrets.token_urlsafe(32)))).lastrowid
                        student={'id':uid}
                    c.execute('DELETE FROM sessions WHERE user=?',(student['id'],))
                    c.execute('INSERT INTO student_phones VALUES(?,?) ON CONFLICT(user) DO UPDATE SET phone=excluded.phone',(student['id'],phone_number(d['phone'])))
                    c.execute("INSERT INTO student_profiles(user,display_name,class_name) VALUES(?,?,?) ON CONFLICT(user) DO UPDATE SET display_name=excluded.display_name,class_name=excluded.class_name",(student['id'],d['display_name'].strip()[:120],d.get('class_name','')[:80]))
                    if d.get('size_product'):
                        pid=int(d['size_product']); size=d.get('size_value','')
                        if size not in ['XS','S','M','L','XL','XXL'] or not c.execute('SELECT 1 FROM products WHERE id=? AND school=?',(pid,target)).fetchone(): raise ValueError()
                        c.execute("INSERT INTO student_sizes(user,product,size) VALUES(?,?,?) ON CONFLICT(user,product) DO UPDATE SET size=excluded.size",(student['id'],pid,size))
                elif path=='/student-size' and role in ['admin','school']:
                    target=int(d['school']) if role=='admin' else school
                    student=c.execute("SELECT id FROM users WHERE school=? AND login=? AND role='student'",(target,d['login'].strip())).fetchone()
                    product=c.execute("SELECT id FROM products WHERE school=? AND id=?",(target,int(d['product']))).fetchone()
                    size=d['size'].strip()
                    if not student or not product or size not in ['XS','S','M','L','XL','XXL']: raise ValueError()
                    c.execute("INSERT INTO student_sizes(user,product,size) VALUES(?,?,?) ON CONFLICT(user,product) DO UPDATE SET size=excluded.size",(student['id'],product['id'],size))
                elif path=='/product' and role=='admin':
                    target=int(d['school']); price=int(d['price']); stock=int(d['stock'])
                    if min(price,stock)<0 or not c.execute('SELECT 1 FROM schools WHERE id=?',(target,)).fetchone(): raise ValueError()
                    c.execute('INSERT INTO products(school,name,price,stock) VALUES(?,?,?,?)',(target,d['name'],price,stock))
                else: return send(page('Access denied'),'403 Forbidden')
                return redirect('/portal?tab='+('products' if path in ['/product','/product-edit'] else 'orders' if path in ['/admin-status','/record-payment','/shipment','/deliver'] else 'students') if role=='admin' else '/portal')
            except (ValueError,KeyError,TypeError,csv.Error,sqlite3.IntegrityError):
                c.rollback()
                if path=='/enquiry': return send(page('<h2>Please check your enquiry details.</h2><a href="/company/contact">Return to enquiry form</a>'),'400 Bad Request')
                return send(page('<h2>Invalid or duplicate entry</h2><a href="/portal">Return</a>'),'400 Bad Request')
        if path=='/': return send(page(HOME))
        if path.startswith('/company/'):
            content=PAGES.get(path.split('/')[-1])
            return send(page(content or 'Not found'), '200 OK' if content else '404 Not Found')
        if path not in ['/portal','/admin-login','/student-login']: return send(page('Not found'),'404 Not Found')
        if path=='/student-login' and u and u['role']!='student': u=None
        if path=='/admin-login' and u and u['role']=='student': u=None
        options=''.join(f'<option value="{s["id"]}">{e(s["name"])}</option>' for s in schools)
        if not u:
            if path=='/admin-login':
                return send(page('<h1>Staff sign in</h1>'+form('/login','<select name="school">'+options+'<option value="0">U4M administration</option></select>'+inp('login','Staff login')+inp('password','Password','password'))))
            choices=''.join(f'<option value="{e(x["name"])}" data-id="{x["id"]}"></option>' for x in schools)
            return send(page("""<style>.myu{display:grid;grid-template-columns:1fr 1fr;gap:40px;align-items:center;padding:clamp(24px,6vw,80px);min-height:65vh;background:linear-gradient(135deg,#fff,#e8dfff);border-radius:28px;color:#282044}.myu h1{font-size:clamp(48px,7vw,90px);color:#5942ac}.myu .panel{background:white;padding:32px;border-radius:24px;box-shadow:0 20px 60px #5744a526}.myu label{display:block;margin:16px 0 8px;font-weight:600}.myu input,.myu button{box-sizing:border-box;width:100%;padding:15px;border-radius:12px}.myu input{border:1px solid #c9c0e4;background:#faf9ff}.myu button{margin-top:20px;background:#6248c7;color:white;border:0;cursor:pointer}.myu input:focus{outline:2px solid #7562db}@media(max-width:700px){.myu{grid-template-columns:1fr}}</style><section class="myu"><div><small>YOUR UNIFORM PORTAL</small><h1>My U4M</h1><p>Uniforms that care. Your uniform orders and support in one place.</p></div><div class="panel"><h2>Welcome to My U4M</h2><form method="post" action="/otp-start" id="myu-form"><label for="inst">Your Institution</label><div style="display:flex;gap:8px;align-items:center"><input id="inst" list="institutions" required placeholder="Search your institution" autocomplete="off"><button type="button" id="institution-toggle" aria-label="Browse institutions" aria-expanded="false" style="width:48px;flex:0 0 48px;margin:0;padding:15px 0">▼</button></div><div id="institution-menu" hidden style="max-height:220px;overflow:auto;border:1px solid #d8d2e8;border-radius:12px;margin-top:6px;background:white"></div><datalist id="institutions">"""+choices+"""</datalist><input type="hidden" name="school" id="school"><label for="unique">Your Unique Number</label><input id="unique" name="login" required placeholder="Enter your unique number"><div id="verify" hidden><label for="phone">Registered phone number</label><input id="phone" name="phone" type="tel" autocomplete="tel"></div><button>Sign In →</button></form></div></section><script>const f=document.getElementById('myu-form'),i=document.getElementById('inst'),v=document.getElementById('verify'),p=document.getElementById('phone');const toggle=document.getElementById('institution-toggle'),menu=document.getElementById('institution-menu');for(const o of document.querySelectorAll('#institutions option')){const b=document.createElement('button');b.type='button';b.textContent=o.value;b.style.cssText='display:block;text-align:left;margin:0;border-radius:0;background:white;color:#282044;padding:12px';b.addEventListener('click',()=>{i.value=o.value;i.setCustomValidity('');menu.hidden=true;toggle.setAttribute('aria-expanded','false');i.focus()});menu.appendChild(b)}if(!menu.children.length)menu.textContent='No institutions registered yet';toggle.addEventListener('click',()=>{menu.hidden=!menu.hidden;toggle.setAttribute('aria-expanded',String(!menu.hidden))});i.addEventListener('input',()=>i.setCustomValidity(''));f.addEventListener('submit',ev=>{const m=Array.from(document.querySelectorAll('#institutions option')).find(o=>o.value===i.value);if(!m){ev.preventDefault();i.setCustomValidity('Select a registered institution');i.reportValidity();return}document.getElementById('school').value=m.dataset.id;if(v.hidden){ev.preventDefault();v.hidden=false;p.required=true;p.focus()}});</script>"""))
        csrf=u['csrf']; role=u['role']; school=u['school']
        body='<h1>'+e(role.title())+' dashboard</h1>'+form('/logout','Sign out ',csrf)
        if role=='admin':
            tab=env.get('QUERY_STRING','').split('tab=')[-1].split('&')[0]
            if tab not in ['students','products','orders','settings']: tab='students'
            body='<style>.adminnav{display:flex;gap:12px;flex-wrap:wrap;margin:20px 0}.adminnav a{padding:12px 20px;border-radius:12px;background:#eee8ff;color:#39276b}.adminnav a.active{background:#5942ac;color:white}.adminpanel{padding:24px;border:1px solid #ddd4ef;border-radius:18px;margin:16px 0}.adminpanel form{display:flex;flex-wrap:wrap;gap:12px}.adminpanel input,.adminpanel select{min-width:140px;max-width:100%}.adminpanel details{margin:12px 0}</style><h1>U4M Administration</h1><nav class="adminnav">'+''.join('<a class="'+('active' if tab==k else '')+'" href="/portal?tab='+k+'">'+v+'</a>' for k,v in [('students','Students'),('products','Products'),('orders','Orders'),('settings','More')])+'</nav><div class="adminpanel">'
            scope='<label>Institution<select name="school" required>'+options+'</select></label>'
            if tab=='students':
                body+='<h2>Students</h2><details><summary>+ Add institution</summary>'+form('/school',inp('name','Institution name'),csrf)+'</details>'
                products=c.execute('SELECT products.id,products.name,schools.name AS institution FROM products JOIN schools ON schools.id=products.school ORDER BY schools.name,products.name').fetchall()
                sizes=''.join('<option>'+x+'</option>' for x in ['XS','S','M','L','XL','XXL'])
                product_options=''.join('<option value="'+e(p['id'])+'">'+e(p['institution'])+' / '+e(p['name'])+'</option>' for p in products)
                body+='<h3>Add or update student</h3>'+form('/student-profile',scope+inp('login','GR number')+inp('display_name','Student name')+inp('phone','Registered mobile','tel')+'<input name="class_name" placeholder="Class / division (optional)"><label>Uniform product<select name="size_product"><option value="">Choose later</option>'+product_options+'</select></label><label>Size<select name="size_value">'+sizes+'</select></label>',csrf).replace('<button>Submit</button>','<button>Save student</button>')
                body+='<details><summary>Bulk student import</summary>'+form('/student-import',scope+'<p>CSV headers: gr_number,name,class,phone</p><input type="file" accept=".csv" onchange="this.files[0].text().then(t=>this.form.elements.csv.value=t)"><textarea required name="csv" placeholder="gr_number,name,class,phone"></textarea>',csrf).replace('<button>Submit</button>','<button>Import students</button>')+'</details>'
                body+='<h3>Student directory</h3>'+table(c.execute("SELECT schools.name AS institution,users.login AS gr_number,student_profiles.display_name AS name,student_profiles.class_name AS class,COALESCE((SELECT group_concat(products.name || ': ' || student_sizes.size, ', ') FROM student_sizes JOIN products ON products.id=student_sizes.product WHERE student_sizes.user=users.id),'') AS sizes FROM users JOIN schools ON schools.id=users.school LEFT JOIN student_profiles ON student_profiles.user=users.id WHERE users.role='student' ORDER BY schools.name,users.login"),['institution','gr_number','name','class','sizes'])
            elif tab=='products':
                body+='<h2>Products</h2><h3>Add product</h3>'+form('/product',scope+inp('name','Product name')+inp('price','Price in INR','number')+inp('stock','Stock','number'),csrf).replace('<button>Submit</button>','<button>Add product</button>')
                body+=table(c.execute('SELECT products.id,schools.name AS institution,products.name,price,stock FROM products JOIN schools ON schools.id=products.school ORDER BY schools.name,products.name'),['id','institution','name','price','stock'])
                body+='<details><summary>Edit product</summary>'+form('/product-edit',inp('product','Product ID','number')+inp('name','Product name')+inp('price','Price in INR','number')+inp('stock','Stock','number'),csrf)+'</details>'
            elif tab=='orders':
                body+='<h2>Orders</h2>'+table(c.execute('SELECT * FROM orders ORDER BY id DESC'),['id','school','user','product','size','qty','total','status'])
                body+='<h2 id="payments">Payment reconciliation</h2><p>Record only payments independently confirmed in your bank or payment provider account. Online gateway not connected.</p>'+form('/record-payment',inp('id','Order ID','number')+inp('amount','Received amount in INR','number')+inp('reference','Unique bank / payment reference'),csrf)
                body+=table(c.execute('SELECT order_id,reference,amount FROM payment_receipts ORDER BY order_id DESC'),['order_id','reference','amount'])
                body+='<h2 id="shipments">Shipment tracking</h2>'+form('/shipment',inp('id','Order ID','number')+inp('carrier','Courier name')+inp('tracking','Tracking number'),csrf)+table(c.execute('SELECT * FROM shipment_details ORDER BY order_id DESC'),['order_id','carrier','tracking'])
                body+='<h2 id="orders">Order fulfilment</h2>'+form('/admin-status',inp('id','Order ID','number')+'<select name="status">'+''.join('<option>'+x+'</option>' for x in ['Confirmed','In production','Ready','Dispatched','Delivered','Cancelled'])+'</select>',csrf)
            else:
                body+='<h2>More settings</h2>'+form('/user',scope+'<input type="hidden" name="role" value="school">'+inp('login','Manager login')+inp('password','Password (10+ characters)','password'),csrf)
                body+='<h3>Support</h3>'+table(c.execute('SELECT * FROM tickets'),['id','school','message','status'])+form('/resolve',inp('id','Ticket ID','number'),csrf)
                body+='<h2 id="enquiries">Corporate enquiries</h2>'+table(c.execute('SELECT * FROM enquiries ORDER BY id DESC LIMIT 200'),['id','company','contact','email','phone','address','industry','employees','solutions','fabric','message'])
            return send(page(body+'</div>'+form('/logout','Sign out',csrf)))
        fields=['id','product','size','qty','total','status']
        if role=='student':
            products=c.execute('SELECT * FROM products WHERE school=?',(school,)).fetchall()
            profile=c.execute('SELECT * FROM student_profiles WHERE user=?',(u['id'],)).fetchone()
            if profile: body+='<h2>Welcome, '+e(profile['display_name'])+'</h2><p>'+e(profile['class_name'])+'</p>'
            saved={r['product']:r['size'] for r in c.execute('SELECT product,size FROM student_sizes WHERE user=?',(u['id'],))}
            body+='<h2>Your uniform catalogue</h2><div class="grid">'
            for x in products:
                body+='<article><h3>'+e(x['name'])+'</h3><p>₹'+str(x['price'])+' · '+str(x['stock'])+' available</p>'+form('/order',f'<input type="hidden" name="product" value="{x["id"]}"><select name="size">'+''.join('<option'+(' selected' if saved.get(x['id'])==s else '')+'>'+s+'</option>' for s in ['XS','S','M','L','XL','XXL'])+'</select>'+inp('qty','Quantity','number'),csrf).replace('<button>Submit</button>','<button>Add to cart</button>')+'</article>'
            body+='</div><h2>Your shopping cart</h2><p>Combine individual garments into a complete uniform set. Quantities can be changed by adding the same item and size again.</p>'
            cart=c.execute('SELECT cart_items.*,products.name,products.price FROM cart_items JOIN products ON products.id=cart_items.product WHERE cart_items.user=? AND products.school=?',(u['id'],school)).fetchall()
            total=0
            for item in cart:
                total+=item['qty']*item['price']
                body+='<p>'+e(item['name'])+' · '+e(item['size'])+' · '+e(item['qty'])+' × ₹'+e(item['price'])+'</p>'+form('/cart-remove','<input type="hidden" name="product" value="'+e(item['product'])+'"><input type="hidden" name="size" value="'+e(item['size'])+'">Remove item',csrf)
            if cart: body+='<h3>Total: ₹'+e(total)+'</h3>'+form('/checkout','Place order — payment pending',csrf)
            else: body+='<p>Your cart is empty.</p>'
            body+='<h2>Delivery tracking</h2>'+table(c.execute('SELECT shipment_details.order_id,carrier,tracking,orders.status FROM shipment_details JOIN orders ON orders.id=shipment_details.order_id WHERE orders.user=?',(u['id'],)),['order_id','carrier','tracking','status'])
            body+='<h2>Orders</h2>'+table(c.execute('SELECT * FROM orders WHERE user=?',(u['id'],)),fields)+'<h2>Replacement or support request</h2>'+form('/ticket','<textarea required name="message" placeholder="Describe the issue"></textarea>',csrf)+table(c.execute('SELECT * FROM tickets WHERE user=?',(u['id'],)),['id','message','status'])
        else:
            orders=c.execute('SELECT * FROM orders'+(' WHERE school=?' if role=='school' else ''),(school,) if role=='school' else ()).fetchall()
            body+='<h2>Orders</h2>'+table(orders,['school','user']+fields)+form('/confirm' if role=='school' else '/deliver',inp('id','Order ID','number')+('Confirm collected payment' if role=='school' else 'Mark delivered (legacy confirmed orders)'),csrf)
            body+='<h2 id="support">Support requests</h2>'+table(c.execute('SELECT * FROM tickets'+(' WHERE school=?' if role=='school' else ''),(school,) if role=='school' else ()),['id','school','message','status'])
            if role=='admin':
                body+=form('/resolve',inp('id','Ticket ID','number'),csrf)+'<h2>Add institution</h2>'+form('/school',inp('name','School name'),csrf)+'<h2>Add product</h2>'+form('/product','<select name="school">'+options+'</select>'+inp('name','Product name')+inp('price','Price in INR','number')+inp('stock','Stock','number'),csrf)
            scope='<select name="school">'+options+'</select>' if role=='admin' else ''
            students=c.execute("SELECT users.school,users.login,COALESCE(student_profiles.display_name,'') AS name,COALESCE(student_profiles.class_name,'') AS class FROM users LEFT JOIN student_profiles ON users.id=student_profiles.user WHERE users.role='student'"+(' AND users.school=?' if role=='school' else '')+' ORDER BY users.school,users.login',(school,) if role=='school' else ()).fetchall()
            body+='<h2 id="students">Student directory</h2>'+table(students,['school','login','name','class'])
            body+='<h2 id="import">Bulk student import</h2><p>Upload an Excel-compatible CSV file or paste rows. Required headers: gr_number,name,class,phone. Optional size columns: size_PRODUCTID. Preserve IDs and phone numbers as text. Maximum 2,000 rows.</p>'+form('/student-import',scope+'<label>Choose CSV file<input type="file" accept=".csv,text/csv" id="studentFile"></label><p><a download="u4m-students.csv" href="data:text/csv;charset=utf-8,gr_number%2Cname%2Cclass%2Cphone%0A">Download student template</a></p><textarea required id="studentCsv" name="csv" rows="8" placeholder="gr_number,name,class,phone"></textarea><p id="importStatus" aria-live="polite"></p>',csrf).replace('<button>Submit</button>','<button>Import students</button>')+"""<script>document.getElementById('studentFile').addEventListener('change',async function(){const f=this.files[0],status=document.getElementById('importStatus');if(!f)return;if(f.size>500000){status.textContent='File too large. Split into smaller batches.';return;}try{document.getElementById('studentCsv').value=await f.text();status.textContent='File loaded. Review the contents before importing.';}catch(e){status.textContent='Unable to read file.';}});</script>"""

            body+='<h2>Add or update student</h2>'+form('/student-profile',scope+inp('login','GR number / Student ID')+inp('display_name','Student name')+inp('phone','Registered guardian phone','tel')+'<input name="class_name" placeholder="Class / division">',csrf).replace('<button>Submit</button>','<button>Save student</button>')
            body+='<h2>Saved uniform sizes</h2>'+table(c.execute('SELECT id,school,name FROM products'+(' WHERE school=?' if role=='school' else ''),(school,) if role=='school' else ()),['id','school','name'])+form('/student-size',scope+inp('login','GR number / Student ID')+inp('product','Product ID','number')+'<select name="size">'+''.join('<option>'+s+'</option>' for s in ['XS','S','M','L','XL','XXL'])+'</select>',csrf)
            if role=='admin': body+='<h2>Create institution manager (optional)</h2>'+form('/user',('<select name="school">'+options+'</select><select name="role"><option>school</option></select>' if role=='admin' else '')+inp('login','Login ID')+inp('password','Password (10+ characters)','password'),csrf)
        if role=='admin': body+='</div></div>'
        return send(page(body))
init()
if __name__=='__main__':
    make_server('0.0.0.0',int(os.getenv('PORT','8000')),app).serve_forever()

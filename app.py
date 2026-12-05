
from corporate import NAV, HOME, PAGES
import os, sqlite3, secrets, hashlib, hmac, html, urllib.parse
from wsgiref.simple_server import make_server
from http.cookies import SimpleCookie
from pathlib import Path
DB=os.getenv("DB_PATH","u4m.sqlite3")
def db():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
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
        CREATE TABLE IF NOT EXISTS student_sizes(user INTEGER NOT NULL REFERENCES users(id), product INTEGER NOT NULL REFERENCES products(id), size TEXT NOT NULL, PRIMARY KEY(user,product));
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user INTEGER,csrf TEXT,expires INTEGER);
        """)
        if not c.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
            password=os.getenv("ADMIN_PASSWORD")
            if password: c.execute("INSERT INTO users(school,role,login,pw) VALUES(0,'admin','admin',?)",(hashpw(password),))
        if os.getenv("DEMO_MODE")=="1":
            c.execute("INSERT OR IGNORE INTO schools VALUES(1,'Demo Academy')")
            for role,login,pw in [('student','ST100','student123'),('school','school','school123')]:
                c.execute("INSERT OR IGNORE INTO users(school,role,login,pw) VALUES(1,?,?,?)",(role,login,hashpw(pw)))
            if not c.execute("SELECT 1 FROM products WHERE school=1").fetchone():
                c.execute("INSERT INTO products(school,name,price,stock) VALUES(1,'School shirt',450,100),(1,'School trousers',550,100)")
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
        start(status,[('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store'),('X-Content-Type-Options','nosniff'),('X-Frame-Options','DENY')]+headers); return [body]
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
                if length>16000: raise ValueError()
                d={k:v[0] for k,v in urllib.parse.parse_qs(env['wsgi.input'].read(length).decode()).items()}
                if path=='/login':
                    a=c.execute('SELECT * FROM users WHERE school=? AND login=?',(int(d['school']),d['login'])).fetchone()
                    if not a or not verify(d['password'],a['pw']): return send(page('<h2>Invalid login</h2><a href="/portal">Try again</a>'),'403 Forbidden')
                    t=secrets.token_urlsafe(32); c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(t,a['id'],secrets.token_hex(24),int(time.time())+28800))
                    return redirect(headers=[('Set-Cookie',f'sid={t}; Path=/; HttpOnly; SameSite=Lax'+('' if os.getenv('LOCAL_HTTP')=='1' else '; Secure'))])
                if not u or not hmac.compare_digest(d.get('csrf',''),u['csrf']): return send(page('Access denied'),'403 Forbidden')
                role=u['role']; school=u['school']
                if path=='/logout': c.execute('DELETE FROM sessions WHERE token=?',(token,))
                elif path=='/order' and role=='student':
                    qty=int(d['qty']); size=d['size']; prod=c.execute('SELECT * FROM products WHERE id=? AND school=?',(int(d['product']),school)).fetchone()
                    if not prod or qty<1 or qty>prod['stock'] or size not in ['XS','S','M','L','XL','XXL']: raise ValueError()
                    c.execute('UPDATE products SET stock=stock-? WHERE id=?',(qty,prod['id']))
                    c.execute('INSERT INTO orders(user,school,product,size,qty,total) VALUES(?,?,?,?,?,?)',(u['id'],school,prod['id'],size,qty,qty*prod['price']))
                elif path=='/ticket' and role=='student': c.execute('INSERT INTO tickets(user,school,message) VALUES(?,?,?)',(u['id'],school,d['message'][:1000]))
                elif path=='/confirm' and role=='school': c.execute("UPDATE orders SET status='Confirmed' WHERE id=? AND school=? AND status='Pending'",(int(d['id']),school))
                elif path=='/deliver' and role=='admin': c.execute("UPDATE orders SET status='Delivered' WHERE id=? AND status='Confirmed'",(int(d['id']),))
                elif path=='/resolve' and role=='admin': c.execute("UPDATE tickets SET status='Resolved' WHERE id=?",(int(d['id']),))
                elif path=='/school' and role=='admin': c.execute('INSERT INTO schools(name) VALUES(?)',(d['name'],))
                elif path=='/user' and role in ['admin','school']:
                    target=int(d['school']) if role=='admin' else school
                    r=d['role'] if role=='admin' else 'student'
                    if r not in ['student','school'] or len(d['password'])<10 or not c.execute('SELECT 1 FROM schools WHERE id=?',(target,)).fetchone(): raise ValueError()
                    c.execute('INSERT INTO users(school,role,login,pw) VALUES(?,?,?,?)',(target,r,d['login'],hashpw(d['password'])))
                elif path=='/student-profile' and role in ['admin','school']:
                    target=int(d['school']) if role=='admin' else school
                    student=c.execute("SELECT id FROM users WHERE school=? AND login=? AND role='student'",(target,d['login'].strip())).fetchone()
                    if not student or not d['display_name'].strip(): raise ValueError()
                    c.execute("INSERT INTO student_profiles(user,display_name,class_name) VALUES(?,?,?) ON CONFLICT(user) DO UPDATE SET display_name=excluded.display_name,class_name=excluded.class_name",(student['id'],d['display_name'].strip()[:120],d.get('class_name','')[:80]))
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
                return redirect()
            except (ValueError,KeyError,sqlite3.IntegrityError): return send(page('<h2>Invalid or duplicate entry</h2><a href="/portal">Return</a>'),'400 Bad Request')
        if path=='/': return send(page(HOME))
        if path.startswith('/company/'):
            content=PAGES.get(path.split('/')[-1])
            return send(page(content or 'Not found'), '200 OK' if content else '404 Not Found')
        if path!='/portal': return send(page('Not found'),'404 Not Found')
        options=''.join(f'<option value="{s["id"]}">{e(s["name"])}</option>' for s in schools)
        if not u: return send(page('<h1>My U4M</h1><p>Select your institution and sign in.</p>'+form('/login','<select name="school">'+options+'<option value="0">U4M administration</option></select>'+inp('login','GR number / Student ID / staff login')+inp('password','Private access code / password','password'))))
        csrf=u['csrf']; role=u['role']; school=u['school']
        body='<h1>'+e(role.title())+' dashboard</h1>'+form('/logout','Sign out ',csrf)
        fields=['id','product','size','qty','total','status']
        if role=='student':
            products=c.execute('SELECT * FROM products WHERE school=?',(school,)).fetchall()
            profile=c.execute('SELECT * FROM student_profiles WHERE user=?',(u['id'],)).fetchone()
            if profile: body+='<h2>Welcome, '+e(profile['display_name'])+'</h2><p>'+e(profile['class_name'])+'</p>'
            saved={r['product']:r['size'] for r in c.execute('SELECT product,size FROM student_sizes WHERE user=?',(u['id'],))}
            body+='<h2>Your uniform catalogue</h2><div class="grid">'
            for x in products:
                body+='<article><h3>'+e(x['name'])+'</h3><p>₹'+str(x['price'])+' · '+str(x['stock'])+' available</p>'+form('/order',f'<input type="hidden" name="product" value="{x["id"]}"><select name="size">'+''.join('<option'+(' selected' if saved.get(x['id'])==s else '')+'>'+s+'</option>' for s in ['XS','S','M','L','XL','XXL'])+'</select>'+inp('qty','Quantity','number'),csrf)+'</article>'
            body+='</div><h2>Orders</h2>'+table(c.execute('SELECT * FROM orders WHERE user=?',(u['id'],)),fields)+'<h2>Replacement or support request</h2>'+form('/ticket','<textarea required name="message" placeholder="Describe the issue"></textarea>',csrf)+table(c.execute('SELECT * FROM tickets WHERE user=?',(u['id'],)),['id','message','status'])
        else:
            orders=c.execute('SELECT * FROM orders'+(' WHERE school=?' if role=='school' else ''),(school,) if role=='school' else ()).fetchall()
            body+='<h2>Orders</h2>'+table(orders,['school','user']+fields)+form('/confirm' if role=='school' else '/deliver',inp('id','Order ID','number')+('Confirm collected payment' if role=='school' else 'Mark delivered'),csrf)
            body+='<h2>Support requests</h2>'+table(c.execute('SELECT * FROM tickets'+(' WHERE school=?' if role=='school' else ''),(school,) if role=='school' else ()),['id','school','message','status'])
            if role=='admin':
                body+=form('/resolve',inp('id','Ticket ID','number'),csrf)+'<h2>Add institution</h2>'+form('/school',inp('name','School name'),csrf)+'<h2>Add product</h2>'+form('/product','<select name="school">'+options+'</select>'+inp('name','Product name')+inp('price','Price in INR','number')+inp('stock','Stock','number'),csrf)
            scope='<select name="school">'+options+'</select>' if role=='admin' else ''
            body+='<h2>Student profiles</h2>'+form('/student-profile',scope+inp('login','GR number / Student ID')+inp('display_name','Student name')+'<input name="class_name" placeholder="Class / division">',csrf)
            body+='<h2>Saved uniform sizes</h2>'+table(c.execute('SELECT id,school,name FROM products'+(' WHERE school=?' if role=='school' else ''),(school,) if role=='school' else ()),['id','school','name'])+form('/student-size',scope+inp('login','GR number / Student ID')+inp('product','Product ID','number')+'<select name="size">'+''.join('<option>'+s+'</option>' for s in ['XS','S','M','L','XL','XXL'])+'</select>',csrf)
            body+='<h2>Create account</h2>'+form('/user',('<select name="school">'+options+'</select><select name="role"><option>student</option><option>school</option></select>' if role=='admin' else '')+inp('login','Login ID')+inp('password','Password (10+ characters)','password'),csrf)
        return send(page(body))
init()
if __name__=='__main__':
    make_server('0.0.0.0',int(os.getenv('PORT','8000')),app).serve_forever()

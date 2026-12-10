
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
    return ('<!doctype html><html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>U4M | Uniforms that care</title><link rel="stylesheet" href="/style.css"><header><a href="/"><img src="/logo.webp" alt="U4M"></a><nav><a href="/">Home</a><a href="/#industries">Industries</a><a href="/portal">My U4M</a></nav></header><main>'+body+'</main><footer>U4M · Uniforms that care</footer></html>').encode()
def app(env,start):
    import time
    path=env['PATH_INFO']; method=env['REQUEST_METHOD']
    def send(body,status='200 OK',headers=[]):
        start(status,[('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store'),('X-Content-Type-Options','nosniff'),('X-Frame-Options','DENY')]+headers); return [body]
    def redirect(path='/portal',headers=[]): return send(b'', '303 See Other',[('Location',path)]+headers)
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
                    if not a or (a['role'] != 'student' and d.get('staff') != '1') or not verify(d['password'],a['pw']): return send(page('<h2>Invalid login</h2><a href="/portal">Try again</a>'),'403 Forbidden')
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
                elif path=='/product' and role=='admin':
                    target=int(d['school']); price=int(d['price']); stock=int(d['stock'])
                    if min(price,stock)<0 or not c.execute('SELECT 1 FROM schools WHERE id=?',(target,)).fetchone(): raise ValueError()
                    c.execute('INSERT INTO products(school,name,price,stock) VALUES(?,?,?,?)',(target,d['name'],price,stock))
                else: return send(page('Access denied'),'403 Forbidden')
                return redirect()
            except (ValueError,KeyError,sqlite3.IntegrityError): return send(page('<h2>Invalid or duplicate entry</h2><a href="/portal">Return</a>'),'400 Bad Request')
        if path=='/':
            return send(page('<section class="hero"><small>BUILT FOR PEOPLE AT WORK</small><h1>Uniforms that care.</h1><p>Workwear and uniform solutions for institutions and businesses.</p><a class="cta" href="/portal">My U4M portal →</a></section><h2 id="industries">Industries we serve</h2><div class="grid">'+''.join('<article><h3>'+x+'</h3><p>'+y+'</p></article>' for x,y in [('Industrial workwear','Practical uniforms for demanding workplaces.'),('Education','School-specific uniforms and easy reordering.'),('Healthcare','Professional clinical and support uniforms.'),('Hospitality','Uniforms for service teams.'),('Corporate','Consistent professional apparel.')])+'</div><h2>From design to delivery</h2><p>Custom manufacturing, sampling, bulk supply and ongoing uniform management.</p>'))
        if path not in ['/portal','/admin-login']: return send(page('Not found'),'404 Not Found')
        options=''.join(f'<option value="{s["id"]}">{e(s["name"])}</option>' for s in schools)
        if not u:
            if path == '/admin-login':
                return send(page('<h1>Administration sign in</h1>'+form('/login','<select name="school">'+options+'<option value="0">U4M administration</option></select>'+inp('login','Login ID')+inp('password','Password','password')+'<input type="hidden" name="staff" value="1">')))
            choices=''.join(f'<option value="{e(s["name"])}" data-id="{s["id"]}"></option>' for s in schools)
            return send(page("""<style>
            body:has(.myu){background:#fff}body:has(.myu) header{background:#fff;border-bottom:1px solid #eee}body:has(.myu) main{max-width:none;padding:0}body:has(.myu) footer{background:#fff;color:#666;padding:18px 5%;font-size:12px}.myu{display:grid;grid-template-columns:1fr 1fr;min-height:calc(100svh - 130px);color:#171717}.myu>div:first-child{display:flex;flex-direction:column;justify-content:flex-end;padding:clamp(32px,6vw,88px);background:linear-gradient(0deg,#111 0%,#1118 70%,#1115),url('https://images.unsplash.com/photo-1504917595217-d4dc5ebe6122?auto=format&fit=crop&w=1400&q=85') center/cover,#222;color:white}.myu h1{font-size:clamp(40px,5vw,76px);letter-spacing:-.055em;margin:20px 0}.myu small{letter-spacing:.18em;font-weight:700}.myu p{line-height:1.65;max-width:460px}.myu .login-card{align-self:center;width:100%;max-width:540px;margin:auto;padding:clamp(28px,5vw,72px)}.myu .login-card h2{font-size:clamp(30px,3vw,44px);letter-spacing:-.045em;margin:12px 0 8px}.myu .login-card p{color:#666;margin:0 0 28px}.myu form{display:block;padding:0;border:0;margin:0}.myu label{display:block;font-size:14px;font-weight:650;margin:20px 0 8px}.myu input:not([type=hidden]){width:100%;padding:15px;border:1px solid #d5d5d5;border-radius:8px;background:#fafafa;color:#171717}.myu input:focus{outline:2px solid #222;outline-offset:2px}.myu button{width:100%;padding:16px;margin-top:26px;border:0;border-radius:8px;background:#171717;color:white;font-weight:700;cursor:pointer;transition:background .2s}.myu button:hover{background:#444}.myu #verification[hidden]{display:none}@media(max-width:700px){.myu{grid-template-columns:1fr;min-height:0}.myu>div:first-child{min-height:250px;padding:30px}.myu .login-card{padding:36px 24px}.myu h1{font-size:40px}}@media(prefers-reduced-motion:reduce){.myu button{transition:none}}
            </style><section class="myu"><div><small>MY U4M / UNIFORM PORTAL</small><h1>Made for people.<br>Built for purpose.</h1><p>Your uniforms, orders and support. All in one place.</p></div><div class="login-card"><small>MY U4M</small><h2>Welcome back.</h2><p>Sign in to access your uniform portal.</p><form method="post" action="/login" id="myu-form"><label for="institution">Your Institution</label><input id="institution" list="institutions" placeholder="Search your institution" required autocomplete="off"><datalist id="institutions">"""+choices+"""</datalist><input type="hidden" name="school" id="school"><label for="unique">Your Unique Number</label><input id="unique" name="login" required autocomplete="username" placeholder="Enter your unique number"><div id="verification" hidden><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password"></div><button type="submit" id="sign-in">Sign In →</button></form></div></section><script>
            const f=document.getElementById('myu-form'),i=document.getElementById('institution'),v=document.getElementById('verification'),p=document.getElementById('password');i.addEventListener('input',()=>i.setCustomValidity(''));f.addEventListener('submit',ev=>{const match=Array.from(document.querySelectorAll('#institutions option')).find(o=>o.value===i.value);if(!match){ev.preventDefault();i.setCustomValidity('Please select a registered institution');i.reportValidity();return}document.getElementById('school').value=match.dataset.id;if(v.hidden){ev.preventDefault();v.hidden=false;p.required=true;p.focus();}});
            </script>"""))
        csrf=u['csrf']; role=u['role']; school=u['school']
        body='<h1>'+e(role.title())+' dashboard</h1>'+form('/logout','Sign out ',csrf)
        if role=='admin':
            counts=[('Institutions','schools',''),('Registered individuals','users'," WHERE role='student'"),('Orders','orders',''),('Uniform products','products','')]
            body='<style>.master{display:grid;grid-template-columns:220px minmax(0,1fr);gap:24px}.master aside{background:#29204c;color:white;padding:24px;border-radius:18px;align-self:start}.master aside a{display:block;color:white;padding:12px 0}.master article{padding:20px;background:#f4f0ff;border-radius:16px}.master section{margin:24px 0;padding:20px;border:1px solid #ddd;border-radius:16px}@media(max-width:700px){.master{grid-template-columns:1fr}}</style><div class="master"><aside><h2>U4M Admin</h2><a href="#overview">Overview</a><a href="#institutions">Institutions</a><a href="#individuals">Individuals</a><a href="#catalogue">Uniform catalogue</a><a href="#orders">Orders</a><a href="#support">Support</a>'+form('/logout','Sign out',csrf)+'</aside><div><h1 id="overview">Master dashboard</h1><div class="grid">'+''.join('<article><small>'+label+'</small><h2>'+str(c.execute('SELECT COUNT(*) FROM '+tbl+where).fetchone()[0])+'</h2></article>' for label,tbl,where in counts)+'</div>'
            body+='<section id="institutions"><h2>Institutions</h2>'+table(schools,['id','name'])+form('/school',inp('name','Institution name'),csrf)+'</section>'
            body+='<section id="individuals"><h2>Registered individuals</h2>'+table(c.execute("SELECT schools.name AS institution,users.login AS unique_number FROM users JOIN schools ON schools.id=users.school WHERE users.role='student' ORDER BY schools.name,users.login"),['institution','unique_number'])+form('/user','<select name="school">'+options+'</select><input type="hidden" name="role" value="student">'+inp('login','Unique number')+inp('password','Initial password (10+ characters)','password'),csrf)+'</section>'
            body+='<section id="catalogue"><h2>Uniform catalogue</h2>'+table(c.execute('SELECT * FROM products'),['id','school','name','price','stock'])+form('/product','<select name="school">'+options+'</select>'+inp('name','Uniform name')+inp('price','Price in INR','number')+inp('stock','Stock','number'),csrf)+'</section>'
            body+='<section id="orders"><h2>Orders</h2>'+table(c.execute('SELECT * FROM orders'),['id','school','user','product','size','qty','total','status'])+form('/deliver',inp('id','Order ID','number')+'Mark delivered',csrf)+'</section>'
            body+='<section id="support"><h2>Support</h2>'+table(c.execute('SELECT * FROM tickets'),['id','school','message','status'])+form('/resolve',inp('id','Ticket ID','number'),csrf)+'</section></div></div>'
            return send(page(body))
        fields=['id','product','size','qty','total','status']
        if role=='student':
            products=c.execute('SELECT * FROM products WHERE school=?',(school,)).fetchall()
            body+='<h2>Your uniform catalogue</h2><div class="grid">'
            for x in products:
                body+='<article><h3>'+e(x['name'])+'</h3><p>₹'+str(x['price'])+' · '+str(x['stock'])+' available</p>'+form('/order',f'<input type="hidden" name="product" value="{x["id"]}"><select name="size">'+''.join(f'<option>{s}</option>' for s in ['XS','S','M','L','XL','XXL'])+'</select>'+inp('qty','Quantity','number'),csrf)+'</article>'
            body+='</div><h2>Orders</h2>'+table(c.execute('SELECT * FROM orders WHERE user=?',(u['id'],)),fields)+'<h2>Replacement or support request</h2>'+form('/ticket','<textarea required name="message" placeholder="Describe the issue"></textarea>',csrf)+table(c.execute('SELECT * FROM tickets WHERE user=?',(u['id'],)),['id','message','status'])
        else:
            orders=c.execute('SELECT * FROM orders'+(' WHERE school=?' if role=='school' else ''),(school,) if role=='school' else ()).fetchall()
            body+='<h2>Orders</h2>'+table(orders,['school','user']+fields)+form('/confirm' if role=='school' else '/deliver',inp('id','Order ID','number')+('Confirm collected payment' if role=='school' else 'Mark delivered'),csrf)
            body+='<h2>Support requests</h2>'+table(c.execute('SELECT * FROM tickets'+(' WHERE school=?' if role=='school' else ''),(school,) if role=='school' else ()),['id','school','message','status'])
            if role=='admin':
                body+=form('/resolve',inp('id','Ticket ID','number'),csrf)+'<h2>Add institution</h2>'+form('/school',inp('name','School name'),csrf)+'<h2>Add product</h2>'+form('/product','<select name="school">'+options+'</select>'+inp('name','Product name')+inp('price','Price in INR','number')+inp('stock','Stock','number'),csrf)
            body+='<h2>Create account</h2>'+form('/user',('<select name="school">'+options+'</select><select name="role"><option>student</option><option>school</option></select>' if role=='admin' else '')+inp('login','Login ID')+inp('password','Password (10+ characters)','password'),csrf)
        return send(page(body))
init()
if __name__=='__main__':
    make_server('0.0.0.0',int(os.getenv('PORT','8000')),app).serve_forever()

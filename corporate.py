# Corporate presentation only; portal and database remain unchanged.
def _photo(pid, alt, wide=False):
    return '<figure style="margin:0;overflow:hidden;border-radius:8px"><img src="https://images.pexels.com/photos/{0}/pexels-photo-{0}.jpeg?auto=compress&amp;cs=tinysrgb&amp;w={1}" alt="{2}" loading="{3}" style="display:block;width:100%;height:{4};object-fit:cover"><figcaption style="font-size:11px;padding:5px;color:#666">Illustrative photography · Pexels</figcaption></figure>'.format(pid, 1600 if wide else 800, alt, 'eager' if wide else 'lazy', 'clamp(240px,36vw,480px)' if wide else '220px')
NAV = '<a href="/company/who-we-are">About Us</a><a href="/company/uniforms">Uniforms</a><a href="/company/industries">Industries</a><a href="/company/approach">Our Approach</a><a href="/company/contact">Contact</a><a href="/company/contact">Request a quotation</a>'
STYLE = """<style>
.corporate-hero{position:relative}
.hero-portal .portal-focus{transition:transform .2s,box-shadow .2s,background .2s}
body:has(.corporate-hero) .hero-portal .portal-focus:hover,.hero-portal .portal-focus:focus-visible{transform:scale(1.04);box-shadow:0 6px 22px #0004;background:#444}
.hero-scroll{position:absolute;right:18px;bottom:18px;color:#333;text-decoration:none;font-size:12px;animation:scroll-nudge 2s ease-in-out infinite}
@keyframes scroll-nudge{50%{transform:translateY(5px)}}
@media(prefers-reduced-motion:reduce){.hero-scroll{animation:none}.hero-portal .portal-focus{transition:none}}
@media(max-width:800px){.hero-scroll{right:12px;bottom:8px}}
</style>"""
def wrap(body):
    return STYLE + body
def card(slug,title,description,pid):
    return '<a class="sector" href="/company/'+slug+'">'+_photo(pid,title)+'<h3>'+title+'</h3><p>'+description+'</p><span>Explore collection →</span></a>'
def banner(title,description):
    return '<section class="page-banner"><h1>'+title+'</h1><p>'+description+'</p></section>'
def enquiry():
    return '<section class="intro"><h2>Let’s discuss your uniforms.</h2><a class="cta" href="/company/contact">Request a quotation →</a></section>'
cards = '<div class="sector-grid">'+card('education','Schools &amp; Institutions','Uniforms for schools, colleges and educational institutions.',24971955)+card('industrial','Professional Workwear','Practical uniforms for industrial and corporate teams.',3862130)+'</div>'
HOME = wrap('<section class="hero corporate-hero"><div><small>U4M / UNIFORMS THAT CARE</small><h1>Made for people.<br>Built for work.</h1><p>Custom uniform manufacturing for education and professional workplaces.</p></div>'+'<div class="hero-portal" style="background:#fff;color:#171717;padding:36px;border:1px solid #ddd;box-shadow:0 12px 35px #0001"><small>YOUR UNIFORM PORTAL</small><h2 style="font-size:38px;margin:16px 0">myU4M</h2><p>Order uniforms, track orders and access support through your institution.</p><a class="cta portal-focus" href="/portal">Sign in to myU4M →</a><p style="font-size:14px">For students and institutions.</p></div>'+'<a class="hero-scroll" href="#collections" aria-label="Scroll down to collections">Scroll down ↓</a></section><section id="collections"><h2>Two collections. One uniform partner.</h2>'+cards+'</section><section class="intro"><h2>From design to delivery.</h2><p>Fabric selection, sampling, production, quality checks and coordinated supply.</p><a href="/company/who-we-are">About U4M →</a></section><section class="intro"><h2>Need uniforms for another industry?</h2><p>We can discuss custom uniform solutions tailored to your business.</p></section>'+enquiry())
def catalogue(title,description,pid,products):
    return wrap(banner(title,description)+_photo(pid,title,True)+'<section><h2>Our collection</h2><div class="sector-grid">'+''.join('<article><h3>'+name+'</h3><p>'+desc+'</p></article>' for name,desc in products)+'</div></section>'+enquiry())
PAGES = {
'education': catalogue('Schools &amp; Institutions','Coordinated uniforms for everyday school and college life.',24971955,[('School uniforms','Shirts, trousers, shorts, skirts and pinafores.'),('College uniforms','Formal shirts, trousers and blazers.'),('Sportswear','Polos, T-shirts and track pants.'),('Custom branding','Institution colours and embroidered emblems.')]),
'industrial': catalogue('Professional Workwear','Uniforms for manufacturing, logistics, engineering and corporate teams.',3862130,[('Work shirts &amp; trousers','Practical fits and functional pockets.'),('Coveralls','Garments developed around job requirements.'),('Corporate uniforms','Coordinated shirts, polos and trousers.'),('High-visibility workwear','Specifications and any required certification to be agreed and verified.')]),
'who-we-are':wrap(banner('About U4M','Uniforms that care.')+'<section class="intro"><h2>Your manufacturing partner</h2><p>We bring custom garment design, sampling, manufacturing and coordinated bulk supply together for educational institutions and professional workplaces.</p><h2>Our process</h2><p>Brief, fabric selection, sample approval, production, quality checks and delivery.</p></section>'+enquiry()),
'contact':wrap(banner('Request a quotation','Tell us about your uniform requirements.')+'<section class="intro"><h2>Prepare your enquiry</h2><p>Include your organisation, garment types, quantities, size requirements and delivery location. Direct contact details will be published once confirmed.</p><p>Online enquiry submission is not yet available.</p></section>'),
'industries':wrap(banner('Our collections','Uniform solutions for education and professional workplaces.')+cards),
}
PAGES['uniforms']=PAGES['industries']

PAGES['approach']=wrap(banner('Our Approach','From design to delivery.')+'<section class="intro"><p>Requirements, fabric selection, sampling, manufacturing, quality checks and delivery.</p></section>'+enquiry())

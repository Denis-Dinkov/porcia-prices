"""Today's prices and promotions of the four chains, from the open data of the Bulgarian Commission for Consumer Protection,
and the brochure of Kaufland, the one chain whose offers can be read as text (Billa asks robots to stay out, Fantastico blocks them, Lidl's are pictures).

Every chain has to send its prices for the large consumer basket each day: https://kolkostruva.bg/opendata
Run: python3 prices.py   Writes prices.json. Stops without writing when the data looks broken.
A food that is not in the basket, or whose pack size the chain does not say, is left out.
"""
import csv, io, json, re, sys, tempfile, urllib.request, zipfile
from datetime import date
from collections import Counter, defaultdict
from pathlib import Path

SITE = 'https://kolkostruva.bg'
CHAINS = {'131129282': 0, '131071587': 1, '130007884': 2, '206255903': 3, '831556063': 3}  # company number: place in the lists of prices.json
OUT = Path(__file__).parent / 'prices.json'
RAW = {8, 10, 13, *range(15, 26), 29, 30, *range(50, 62)}  # sold by weight, the price is for 1 kg

# food: (categories of the basket, what the name has to say, what it must not say)
FOODS = {
  'kiselo': ({7}, r'.', r'коз|овч|бивол|плод|проте|ягод|ванил|млечнокисел|бебе|лактоз'), 'milk': ({6}, r'.', r'коз|овч|бивол|шоко|какао|лактоз|ферма'),
  'cheese': ({8, 9}, r'сирене', r'коз|овч|биво|топен|крема|пушен|раст|палм|имит|моцар|котидж|салата|паст[аи]|хайвер|смес|на грил|халуми|рикот|маскар|лактоз|настърг|яйц'),
  'kashkaval': ({10, 11}, r'кашкавал', r'коз|овч|биво|топен|пушен|раст|лактоз|пане|соленк|настърг|снакс'),
  'butter': ({12}, r'масло', r'трюф|чесън|билк|коз|спред|маргар|топено|лактоз|фъст'), 'izvara': ({14}, r'извара', r'козе|овч|десерт|баниц'),
  'egg': ({9, 31, 32}, r'яйц', r'пъдпъд|макар|паста|кор[иа]|шокол|майонез'),
  'chicken': ({16}, r'фил', r'марин|пане|слайс|шиш|около|царевич|ц-ца|пушен|печен'), 'beef': ({23, 24}, r'телешк|говеж', r'кост|кайма|марин|език|шкемб'),
  'salmon': ({30}, r'сьомга', r'пуш|марин|пъстър|гравад|бургер'), 'mackerel': ({29, 30}, r'скумр', r'пуш|марин|фил|консер'), 'lentils': ({34}, r'леща', r'червена|био|bio|микс'),
  'beans': ({46}, r'(?:боб|фасул).*(?:бял|зрял)|(?:бял|зрял).*(?:боб|фасул)', r'домат|сос|наден|микс|яхн|зелен|чорба'),
  'redbeans': ({46}, r'червен', r'сос|чили|микс|яхн'), 'blackbeans': ({46}, r'черен', r'сос|чили|микс|яхн'), 'chickpeas': ({46, 47}, r'нахут', r'сос|яхн|хумус|микс'),
  'passata': ({48}, r'пасир|доматено пюре|пасата|passata', r'концентр|28|22|кетчуп|босил|чесън'),
  'rice': ({35}, r'кафяв|пълнозър', r'микс'), 'pasta': ({36, 37}, r'пълнозър', r'кус|лазан|спелта|био|bio'), 'couscous': ({36, 37}, r'ку[сз][ -]?-?ку[сз]', r'зеленч'),
  'bread': ({1, 2, 3, 4}, r'пълнозър', r'тортил|питк|крек|сухар|био|bio|без глутен'), 'flour': ({40, 41}, r'пълнозър', r'ръж|лимец|био|bio|царев|спелта'),
  'sugar': ({38}, r'захар', r'кафяв|пудра|тръст|желир'), 'oil': ({43}, r'екстра|extra|ex\.?v', r'трюф|чили|спрей|кюспе|помас|олио|босил|лимон'), 'vinegar': ({45}, r'ябълк', r'балсам|био|bio'),
  'olives': ({62}, r'маслин', r'паста|пълнени|тапенад|\dкг|крем|/\s*\d|\dх\d|микс'), 'chocolate': ({69}, r'черен|натурал|dark', r'пълн|крем|мента|ягод|бял|млеч|портокал|марципан|десерт|бисквит'),
  'lemon': ({50}, r'лимон', r'био|bio|мрежа'), 'orange': ({51}, r'порток', r'био|bio|мрежа|сок'), 'banana': ({52}, r'банан', r'био|bio'),
  'apple': ({53}, r'ябълк', r'био|bio|бр|печен|чипс|сок'), 'tomato': ({54}, r'домат', r'чери|био|bio|марц|розов'), 'onion': ({55}, r'лук', r'черв|био|bio|мрежа|зелен'),
  'carrot': ({56}, r'морков', r'био|bio|мрежа|бейби'), 'cabbage': ({57}, r'зеле', r'черв|кисел|китай|био|bio'), 'cucumber': ({58}, r'красс?тав', r'кисел|био|bio|бр'),
  'garlic': ({59}, r'чесън', r'грану|био|bio|мрежа|бр'), 'mushroom': ({60}, r'гъби|печурк', r'сушен|консерв|кладн|био|bio'), 'potato': ({61}, r'картоф', r'слад|мрежа|чипс|замраз|био|bio|бейби|пресни'),
}
# The brochure of Kaufland, for foods the basket does not have. The unit is a field of its own there.
BROCHURE = 'https://www.kaufland.bg/aktualni-predlozheniya/oferti.html?kloffer-week=current'
EXTRA = {
  'yogurt': (r'цедено мляко', r'плод|овч|коз|десерт'), 'berries': (r'боровинки', r'сок|мъфин|сладко|йогурт|шоко'), 'strawberry': (r'ягоди', r'сок|сладко|йогурт|шоко'), 'raspberry': (r'малини', r'сок|сладко|йогурт|шоко'),
  'pepper': (r'червени чушки|червен[аи]? пипер', r'печен|постни|лют|млян|туршия|салата|грил'), 'pumpkin': (r'^тиква', r'семки|пюре|баниц'), 'avocado': (r'авокадо', r'масло|дип|хумус'), 'walnuts': (r'орехови ядки|^орехи белени|орех ядка', r'черупк|шоко'),
  'pear': (r'^круши', r'сок|сушен|компот'), 'orange': (r'^портокали', r'сок'), 'grapes': (r'^грозде', r'сок'), 'peach': (r'^праскови', r'компот|сок'), 'mango': (r'^манго', r'сок|сушен|чътни'), 'sweetpotato': (r'сладки картофи|батат', r'чипс|замраз'),
  'spinach': (r'^спанак', r'пюре|баниц|крем'), 'lettuce': (r'маруля|айсберг$', r'салата'), 'broccoli': (r'^броколи', r'крем|супа'), 'cauliflower': (r'^карфиол', r'супа|пане'), 'zucchini': (r'^тиквички', r'пане'), 'eggplant': (r'^патладжан', r'пане|салата'),
  'celery': (r'целина стръкове|стрък.*целина', r'$^'), 'beet': (r'^(?:червено )?цвекло', r'салата|сок'), 'mozzarella': (r'моцарела', r'пане|пица|пръч|салата|бивол'), 'cottage': (r'котидж', r'плод'), 'parmesan': (r'пармезан|parmigiano|grana padano', r'сос|чипс'),
  'cheese': (r'сирене.*краве', r'овч|коз|прясно|топен|крема|раст|салата|моцар|кашкавал'), 'kashkaval': (r'кашкавал.*краве', r'овч|пане|топен|раст'), 'milk': (r'прясно мляко', r'шоко|коз|овч|какао'), 'butter': (r'краве масло', r'спред|топено'),
  'mince': (r'телешк.*(?:мляно|кайма)|кайма.*телешк', r'свин|кюфт|смес'), 'turkey': (r'пуешк.*(?:мляно|кайма)|кайма.*пуешк', r'смес|кюфт'), 'turkeybreast': (r'пуешк.*филе', r'слайс|пушен|варен|печен|деликатес'), 'chicken': (r'пилешк.*филе', r'слайс|пушен|варен|марин|печен|пане'),
  'beef': (r'телешко месо|телешки шол|телешко без кост', r'кайма|мляно|пушен'), 'pork': (r'свинско (?:бон ?)?филе', r'пушен|марин|сушен|деликатес'), 'salmon': (r'сьомга.*филе|филе.*сьомга', r'пуш|марин'), 'mackerel': (r'скумрия', r'пуш|марин|консерв|салата'), 'hake': (r'хек.*филе|филе.*хек', r'пане'), 'shrimp': (r'скариди', r'пане|салата|марин'),
  'tuna': (r'риба тон', r'салата|паст|олио|зехтин'), 'rice': (r'кафяв ориз', r'смес'), 'oats': (r'овесени ядки', r'плод|шоко'), 'flour': (r'пълнозърнесто.*брашно|брашно.*пълнозърн', r'ръж'), 'bulgur': (r'булгур', r'зеленч'), 'quinoa': (r'киноа', r'чипс|салата'),
  'peas': (r'грах.*замраз|замраз.*грах', r'морков'), 'mixveg': (r'смес.*зеленчуц.*замраз|замразени зеленчуци', r'вок|тиган'), 'tortilla': (r'тортил', r'чипс'), 'honey': (r'пчелен мед', r'вафл|бисквит'), 'peanut': (r'фъстъчено масло', r'шоко'), 'tahini': (r'тахан', r'халва|какао'),
  'almonds': (r'^бадеми|бадеми сурови', r'шоко|солен'), 'raisins': (r'стафиди', r'кекс|шоко'), 'olives': (r'черни маслини|червени маслини', r'паста|пълнени'), 'oil': (r'зехтин|маслиново масло', r'кюспе|олио|трюф|чили|маслини'), 'chocolate': (r'черен шоколад', r'пълн|бонбон|мента'),
  'tofu': (r'тофу', r'пушен'), 'corn': (r'сладка царевица', r'чипс'), 'chickpeas': (r'нахут', r'хумус|супа|чипс'), 'egg': (r'^яйца|кокоши яйца', r'шоко|пъдпъд'),
}
SIZE = re.compile(r'(\d+(?:[.,]\d+)?)\s*(кг|kg|килограм|грама?|гр|г|g|мл|ml|л|l)(?![а-яa-z])', re.I)
EGGS = re.compile(r'(?:[lmsлмс]\s?-?\s?|\b)(6|10|12|15|20|30)\s*(?:бр|х|$|\s)', re.I)

def size(food, cat, name, chain):
  """Grams in the pack and whether it is sold loose, or None when the chain does not say."""
  n = name.lower()
  if food == 'egg':
    m = EGGS.search(n)
    return (int(m[1]) * 55, False) if m else None
  if cat in RAW:
    # Meat and fish are always by the kilo: Lidl's "fillet, about 2 kg" is 5.29, and the same brand costs the same in Billa.
    # On the rest Billa and Fantastico write no unit, Kaufland and Lidl say "кг", and without it the pack is unknown.
    return (100, True) if 15 <= cat <= 30 or chain >= 2 or re.search(r'кг|kg', n) else None
  if len(re.findall(r'\d\s*[хx]\s*\d|\d\s*бр', n)): return None
  m = SIZE.search(n)
  if not m: return (100, True) if re.search(r'(?<!\d)\s(?:на )?кг', n) else None
  g = float(m[1].replace(',', '.')) * (1000 if m[2][0] in 'кkлl' and m[2] not in ('мл', 'ml') else 1)
  return (round(g), False) if 40 <= g <= 5000 else None

def rows(z):
  """The usual price of every product of every chain: nearly all of them are the same in the whole country."""
  seen = defaultdict(lambda: (Counter(), Counter(), Counter()))
  for i in z.infolist():
    chain = next((c for k, c in CHAINS.items() if k in i.filename), None)
    if chain is None: continue
    if i.file_size > 200_000_000: raise SystemExit(f'{i.filename} is too large')
    r = csv.reader(io.TextIOWrapper(z.open(i), 'utf-8-sig', errors='replace')); next(r, None)
    for x in r:
      if len(x) < 7 or not x[4].isdigit(): continue
      try: p = round(float(x[5].replace(',', '.') or 0), 2), round(float(x[6].replace(',', '.') or 0), 2)
      except ValueError: continue
      a = seen[chain, x[3]]; a[0][x[2].strip()] += 1; a[1][int(x[4])] += 1; a[2][p] += 1
  most = Counter()
  for (chain, _), a in seen.items(): most[chain] = max(most[chain], sum(a[2].values()))
  for (chain, _), a in seen.items():
    if sum(a[2].values()) >= most[chain] / 3: yield chain, a[0].most_common(1)[0][0], a[1].most_common(1)[0][0], *a[2].most_common(1)[0][0]

def brochure(page):
  """food, grams, price, price before, name, loose, last day. An offer without a weight or for several different things is left out."""
  read, seen = json.JSONDecoder(), set()
  for m in re.finditer(r'\{"offerId":', page):
    try: x, _ = read.raw_decode(page, m.start())
    except ValueError: continue
    text = lambda k: re.sub(r'\s+', ' ', str(x.get(k) or '')).strip()
    if x.get('offerId') in seen or x.get('loyaltyDiscount') or not isinstance(x.get('price'), (int, float)): continue
    seen.add(x['offerId'])
    name, unit = f"{text('title')} {text('subtitle')}".strip(), text('unit').lower()
    s = (100, True) if unit == 'кг' else None
    if not s and (m := SIZE.match(unit)) and not re.search(r'\+|\d\s*[хx]', unit): s = size('', -1, unit, 0)
    if not s and 'яйц' in name.lower() and (m := re.match(r'(\d+)\s*бр', unit)): s = (int(m[1]) * 55, False)
    old = re.match(r'(\d+),(\d\d)', text('formattedOldPrice')); old = float(f'{old[1]}.{old[2]}') if old else None
    if not s or x['price'] <= 0 or not re.fullmatch(r'\d{4}-\d\d-\d\d', text('dateTo')): continue
    k, was = (0.1 if s[1] else 1), old if old and old > x['price'] else None
    for food, (yes, no) in EXTRA.items():
      # some titles are the brand, some the product
      if any(re.search(yes, n, re.I) for n in (name, text('title'), text('subtitle'))) and not re.search(no, name, re.I):
        yield text('dateFrom'), food, (s[0], round(x['price'] * k, 4), was and round(was * k, 4), name[:60], s[1], text('dateTo'))

def offers(z, page='', today=''):
  found = defaultdict(lambda: [[], [], [], []])
  for chain, name, cat, full, promo in rows(z):
    for food, (cats, yes, no) in FOODS.items():
      if cat not in cats or not re.search(yes, name, re.I) or re.search(no, name, re.I): continue
      s = size(food, cat, name, chain)
      if not s: continue
      price = promo if 0 < promo < full else full or promo
      was = full if 0 < promo < full else None
      if price <= 0 or (was and price < was * 0.2): continue
      k = 0.1 if s[1] else 1
      found[food][chain].append((s[0], round(price * k, 4), was and round(was * k, 4), re.sub(r'\s+', ' ', name)[:60], s[1]))
  for start, food, o in brochure(page):
    if start <= today <= o[5]: found[food][0].append(o)
  out = {}
  for food, stores in found.items():
    unit = sorted(o[1] / o[0] for s in stores for o in s); mid = unit[len(unit) // 2]
    keep = []
    for s in stores:
      s = [o for o in s if mid / 4 < o[1] / o[0] < mid * 4]  # far from the rest: a wrong unit
      best = {min(s, key=lambda o: o[1] / o[0]), min(s, key=lambda o: (o[1], o[1] / o[0]))} if s else set()  # the cheapest by weight and the cheapest to take
      keep.append(sorted(best, key=lambda o: o[:2]))
    if any(keep): out[food] = keep
  return out

def main():
  today = str(date.today())
  if len(sys.argv) > 1: file, day, page = open(sys.argv[1], 'rb'), sys.argv[2], open(sys.argv[3], encoding='utf8').read()
  else:
    get = lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={'user-agent': 'price-import/1.0'}), timeout=120)
    day = max(re.findall(r'/opendata_files/(\d{4}-\d\d-\d\d)\.zip', get(SITE + '/opendata').read().decode('utf8', 'replace')))
    file = tempfile.TemporaryFile(); file.write(get(f'{SITE}/opendata_files/{day}.zip').read())
    try: page = get(BROCHURE).read().decode('utf8', 'replace')
    except OSError as e: page = ''; print('No brochure today:', e)
  got = offers(zipfile.ZipFile(file), page, today); per = [sum(bool(s[i]) for s in got.values()) for i in range(4)]
  print(day, len(got), 'foods; per chain:', per)
  if len(got) < 25 or min(per) < 10: raise SystemExit('Too few prices, prices.json is left as it was')
  js = lambda v: json.dumps(v, ensure_ascii=False, separators=(',', ':'))
  OUT.write_text(f'{{"day":"{day}","offers":{{\n' + ',\n'.join(f'"{f}":{js(got[f])}' for f in sorted(got)) + '\n}}\n', encoding='utf8')

if __name__ == '__main__': main()

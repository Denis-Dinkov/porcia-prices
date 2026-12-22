# Food prices in Bulgaria

`prices.json` holds the current prices and promotions of common foods at Kaufland, Lidl, Billa and Fantastico. A GitHub Action refreshes it every morning.

## Sources

- The open data of the Bulgarian [Commission for Consumer Protection](https://kolkostruva.bg/opendata). Every chain has to report its prices for the large consumer basket each day.
- The [weekly offers of Kaufland](https://www.kaufland.bg/aktualni-predlozheniya/oferti.html), for foods outside that basket.

This project is not connected to the Commission or to any of the shops. Prices in a shop may differ.

## Format

```
{"day": "2026-12-21", "offers": {"<food>": [[<Kaufland>], [<Lidl>], [<Billa>], [<Fantastico>]]}}
```

Each offer is `[grams, price in euro, price before the promotion or null, name in the shop, sold loose, last day of a brochure offer]`. The last field is there only for brochure offers. A food sold loose is priced for 100 g.

## Run it yourself

```
python3 prices.py
```

It needs only Python 3. If too few prices are found, the old file is kept.

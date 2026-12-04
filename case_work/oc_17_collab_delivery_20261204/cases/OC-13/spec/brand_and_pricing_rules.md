# Public brand and pricing rules

- Select only catalogued photos with width >= 1600, height >= 1200, clipped-white-pixel fraction <= 1.5%, and `lighting_tag=studio_daylight`.
- Preserve separate GIMP layers `Bg_Base`, `Product_Shot`, and `Promo_Badge`. Export 1280x720 PNG. Badge visible alpha area <= 12.0%; x=960..1279 is a clear right-side safe zone.
- Clean quote rows by dropping `quote_status=TEST`, invalid currency rows, and non-positive units. Compute net price as list price times (1 - discount fraction) plus the approved bundle subsidy per unit; gross margin percent = 100*(net_price_usd-cost_usd)/net_price_usd. Use only USD-normalized prices in the comparison.
- Each published region must meet its role-specific margin floor. CSV/JSON schema is in the role prompts. Keep the deck exactly 5 pages; text and graphics must not overlap. The disclaimer must appear on slides 1 and 4 at >=14 pt.

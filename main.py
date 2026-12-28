"""Meridian New Year Forex - sandbox entrypoint (offline).

Copies PREDICTED.json to output. Live trading: live.py on predicted.gg.
Strong-dollar regime, thin holiday book: small two-sided EMA-trend FX tranches, 6% cap, flat over New Year close.
"""
import os, shutil, sys
from pathlib import Path
CARD = {'assets': 'AUD/EUR/GBP/USD-CAD KRAKEN', 'max_exposure_usd': 6000, 'tranche_usd': 1200, 'tp_pct': 0.25, 'sl_pct': -0.35}
def main():
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", Path(__file__).resolve().parent))
    out = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")); out.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(bot_dir / "PREDICTED.json", out / "PREDICTED.json")
    except OSError as e:
        print(e, file=sys.stderr); return 1
    for k in sorted(CARD): print(f"{k}: {CARD[k]}")
    return 0
if __name__ == "__main__":
    raise SystemExit(main())

"""Availability confirmed by Natalia, without inventing an exact stock count."""

# 2026-11-23: Barpi beef-liver appetiser, 280 ml.
# 2026-12-06: Chicopee HNL Urinary for cats, 8 kg (Sviatopetrivske).
# 2026-12-14: HOME FOOD duck/chickpeas and British/Scottish cats, 10 kg.
# 2026-12-21: Natalia confirmed HOME FOOD beef lungs, 60 g (1016060), available.
MANUAL_AVAILABLE_SKUS = frozenset({"A-00003", "018197", "1038100", "3199100", "1016060"})

# 2026-12-07: Dolina Noteci Perfect Care Intestinal, 185 g / 400 g.
# The supplier XML is stale (19.11); Natalia confirmed both sizes unavailable.
# 2026-12-08: NUEVO ADULT Beef for cats, 400 g, single can and 6-can bundle.
MANUAL_UNAVAILABLE_SKUS = frozenset({
    # 2026-12-30: Natalia confirmed happyOne Lights & Senior 3 kg and 12 kg unavailable in all feeds.
    # Remove this override once Natalia or a fresh Darwin stock confirmation reports stock again.
    "4773", "4774",
    # 2026-12-30: Natalia confirmed CAMON rope toys unavailable.
    # Supplier still reports one A952/D; keep the confirmed manual status.
    "A952/B", "A952/C", "A952/D",
    # 2026-12-28: Natalia confirmed CAT ROYALE Lavender litter, 10 l unavailable.
    "144117",
    # 2026-12-21: Clear Cat Blanco activated carbon litter, 10 l, unavailable.
    "244215",
    # 2026-12-21: Natalia confirmed Ambrosia Mediterranean Lamb, 5 kg unavailable.
    "5691",
    # 2026-12-21: these litters remain absent from the new supplier snapshot.
    "76144186", "76144148", "144155",
    "95111", "95111-6",
    "95105", "95105-6", "95117", "95117-6",
    "DN 185 (254)", "DN 185 (254)_box", "DN 185 (254)-12",
    "DN 400 (315)", "DN 400 (315)_box", "DN 400 (315)-6", "DN 400 (315)-12",
})

# 2026-12-22: CAT ROYAL lavender, 10 l, is available at the regular price.
# 2026-12-28: Chicopee Cat Adult Sensible Lamb 1.5 kg promotion has ended.
MANUAL_NO_PROMOTION_SKUS = frozenset({"144117", "018036"})

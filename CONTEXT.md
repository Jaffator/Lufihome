# LufiHome

Domácí zabezpečení a automatizace: zóny se zastřežují, čidla a kamery hlásí pohyb, poplach se oznamuje do telefonu.

## Language

**Zóna**:
Část domu, kterou lze zastřežit samostatně (např. Garáž).
_Avoid_: Area, oblast

**Výběr zóny**:
Přepínač u zóny: uživatel jím říká, že zónu chce zastřežit. Výběr neznamená, že zóna už je zastřežená.
_Avoid_: switch

**Stav zóny**:
Skutečný stav zóny potvrzený systémem: _zastřeženo_ (secured), _nezastřeženo_ (unsecured) nebo _poplach_ (alert).

**Hlídání kamery**:
Kamera ve své zóně hlídá, když je zóna zastřežená a kamera není **vypnutá ručně**.
_Avoid_: guard

**Ručně vypnutá kamera**:
Kamera, které uživatel hlídání vypnul. Nehlídá, i když je její zóna zastřežená.

**Poplach kamery**:
Kamera zaznamenala pohyb, zatímco hlídala. Trvá, dokud uživatel zónu neodstřeží; v náhledu je vidět blikajícím červeným rámečkem a štítkem POPLACH.

**Živé spojení**:
Spojení prohlížeče se systémem, kterým se změny stavu (zastřežení, poplach) dostanou do telefonu okamžitě. Zelená tečka v hlavičce = spojení je živé.

## Relationships

- **Zóna** má jeden **Stav zóny**; **Výběr zóny** je jen přání, které se ve **Stavu zóny** projeví, až ho systém potvrdí přes **Živé spojení**.
- **Kamera** patří do jedné **Zóny**; **Poplach kamery** vzniká jen během **Hlídání kamery**.

## Flagged ambiguities

- „Secured“ v UI se dřív nezobrazilo, i když byla zóna zastřežená: příčinou bylo spadlé **Živé spojení**, ne nejasnost pojmu.

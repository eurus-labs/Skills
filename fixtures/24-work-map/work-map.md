# Work map

## W-1 Retry a failed payment once
Problem: "A card payment that fails once is never tried again, and we lose the order." (owner, 2026-12-08)
Done when: a declined payment is retried once and the customer sees one charge
Plans: northwind-tools/checkout:doc/plan-1-payment-retry.md
Confirmed: owner, 2026-12-18

## W-2 Receipts name the store
Problem: "Customers cannot tell which shop a receipt came from." (owner, 2026-12-08)
Done when: every receipt shows the store name and address
Plans: northwind-tools/checkout:doc/plan-2-receipt-store-name.md

## W-3 Gift cards at checkout
Problem: "People keep asking to pay with a gift card." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-3-gift-cards.md

## W-4 Address autocomplete
Problem: "Typing the address on a phone is slow and full of mistakes." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-4-address-autocomplete.md

## W-5 Refunds show in the history
Problem: "A refunded order still looks paid in the order history." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-5-refund-history.md

## W-6 Random branch names in billing
Problem: "Branches in billing are named however anyone likes." (owner, 2026-12-08)
No plan: wording change only
PRs: northwind-tools/billing#6

## W-7 Receipt page shows markup
Problem: "The receipt page shows <script>alert(1)</script> as plain text." (owner, 2026-12-08)

## W-8 Search finds nothing
Problem: "Searching an order number finds nothing." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-8-missing-plan.md

## W-9 Ledger totals drift
Problem: "The monthly ledger totals do not add up." (owner, 2026-12-08)
Plans: northwind-tools/ledger-private:doc/plan-9-ledger-rounding.md

## W-10 The cart is slow
Problem: "Adding the fortieth item to the cart takes several seconds." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-10-slow-cart.md

## W-11 Currency shown twice
Problem: "Prices show the currency sign twice." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-11-currency-format.md

## W-12 Coupons expire late
Problem: "An expired coupon was still accepted for a day." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-12-coupon-expiry.md

## W-13 Rounding on receipts
Problem: "The receipt total is one cent off from the card charge." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-13-receipt-rounding.md

## W-14 Dark mode for checkout
Problem: "The checkout page is blinding at night." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-14-checkout-dark-mode.md

## W-15 Saved cards
Problem: "Regular customers type their card again every time." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-15-saved-cards.md@feat/saved-cards

## W-16 Order e-mails arrive twice
Problem: "Some customers get the order e-mail twice." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-16-duplicate-email.md

## W-17 Tax on shipping
Problem: "Shipping is taxed in places where it must not be." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-17-shipping-tax.md

## W-18 Cart empties on reload
Problem: "Reloading the page sometimes empties the cart." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-18-cart-reload.md

## W-19 Double click orders twice
Problem: "A double click on Pay creates two orders." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-19-double-submit.md

## W-20 Accountant cannot export invoices
Problem: "I copy every invoice into a spreadsheet by hand." (owner, 2026-12-08)
Done when: invoices can be downloaded as CSV and PDF
Plans: northwind-tools/checkout:doc/plan-20-invoice-csv.md, northwind-tools/checkout:doc/plan-25-invoice-pdf.md
Confirmed: owner, 2026-12-19

## W-21 Log in stays on the old page
Problem: "After signing in I am back on the start page." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-21-login-redirect.md

## W-22 Weekly sales summary
Problem: "Nobody knows last week's sales without asking." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-22-sales-summary.md

## W-23 Billing address is ignored
Problem: "The billing address is replaced by the shipping address." (owner, 2026-12-08)
No plan: fixed by hand, no plan written
PRs: northwind-tools/billing#23

## W-24 Export totals are wrong
Problem: "The exported totals miss the last day of the month." (owner, 2026-12-08)
Plans: northwind-tools/checkout:doc/plan-24-export-totals.md

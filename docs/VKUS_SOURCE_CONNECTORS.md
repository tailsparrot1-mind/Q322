# Vkus Exchange — source connector batch 1

Status: implementation in review, not yet merged into the working release branch.

## Included sources

The first connector batch supports public indexed discovery for:
- Telegram public pages
- Avito
- Odnoklassniki
- Yula
- YouDo
- Profi.ru
- public forums

Each source is searched separately with a domain allow-list and a dedicated persistent Firefox profile under `~/.vkus/source_profiles/`. Searches run sequentially to limit RAM/CPU use on Kali/VMware. Duplicate URLs and off-domain results are discarded.

## Important distinction

This batch uses the public Bing web index with source-specific domain filters. It is not yet a native authenticated scraper for each platform. It can return only public pages that the index has discovered; it cannot guarantee complete or current coverage, and it does not access private groups, private messages, hidden contacts, or bypass CAPTCHA/login restrictions.

VK remains on the existing authenticated Firefox/Selenium workflow and is not duplicated by this connector module.

## How to test

1. Update to the branch `feature/vkus-real-source-connectors` after review/merge.
2. Open Vkus → Биржа.
3. Enter a niche and choose «Все источники».
4. Wait for the sequential Firefox searches to finish.
5. Double-click a result to open the original page.
6. Verify results against the actual platform and report missing/blocked sources.

The first run may require network access to Bing and each target site. Separate Firefox profiles are created automatically. No paid API or paid hosting is used.

## Automated checks

- Python compile: PASS.
- Source connector unit tests (URL construction, source-domain filtering, alias handling): PASS.
- Live platform scraping in a Russian residential network: NOT YET VERIFIED.
- Authenticated native search and extraction of full post/comment metadata: NOT YET IMPLEMENTED.

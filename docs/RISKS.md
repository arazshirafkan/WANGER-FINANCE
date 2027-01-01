# Risk register

Likelihood and effect: low, medium, high. The owner of the product owns every risk until somebody else is named.

| Risk | Likelihood | Effect | What limits it | Still open |
|---|---|---|---|---|
| Market data shown to people its licence does not cover | high if opened to others | high | Sources can be switched off; the [register](DATA_LICENSES.md) says who may see what | Written permissions |
| FRED values stored although its terms forbid it | high | medium | Documented; `WANGER_DISABLED_SOURCES` | Owner's decision |
| A wrong result misleads somebody | low | high | Reference and random tests, identity check on every read, visible reasons | Check by an independent person |
| Return compared with an index without dividends | certain | low | Said beside the comparison | A licensed total-return index |
| One user sees another's data | low | high | Owner filter on every query; a test tries every route with a foreign id | Outside security review |
| An administrator account is taken over | low | high | Second factor required, no default account, role set on the server only, actions recorded; no access to portfolios | |
| The product counts as investment advice | medium | high | No personal recommendation, notices, answers limited to stored facts | Lawyer in each country |
| The language model invents something | medium | medium | Every sentence is checked against facts or dropped | Larger models untried |
| A source changes or stops | medium | medium | Status shown; nothing is replaced silently | |
| Loss of data | low | high | Backup and a tested restore | The operator must store copies elsewhere |
| Hostile file in an import | low | medium | Limits on size, rows and unpacked size; formulas never run; images rebuilt | |
| AGPL duties overlooked by an operator | medium | medium | Licence and source link | Legal check |
| One maintainer | high | medium | Documents, tests, decisions on record | |

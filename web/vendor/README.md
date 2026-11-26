# web/vendor — bibliotecas embutidas

Bibliotecas de terceiros mantidas **localmente** para a aplicação funcionar
offline (nenhuma requisição externa em runtime). Baixadas uma única vez em
2026-11-26; nenhum dado do projeto foi enviado.

| Arquivo | Versão | Origem | Bytes | SHA-256 (16 primeiros) | Licença |
| --- | --- | --- | ---: | --- | --- |
| `echarts.min.js` | 5.6.1 | `cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js` | 1.034.102 | `bf4a223524e40b77` | Apache-2.0 (cabeçalho ASF preservado) |
| `tabulator.min.js` | 6.7.1 | `cdn.jsdelivr.net/npm/tabulator-tables@6/dist/js/tabulator.min.js` | 455.489 | `4e218e8d309e9b70` | MIT (`/* Tabulator v6.7.1 (c) Oliver Folkerd 2026 */`) |
| `tabulator_midnight.min.css` | 6.7.1 | `cdn.jsdelivr.net/npm/tabulator-tables@6/dist/css/tabulator_midnight.min.css` | 30.385 | `8a90d9f00e93e8c1` | MIT |

## Regras

- Esses arquivos são **vendorizados**: não editar, não substituir por CDN em
  runtime, não carregar de outra origem.
- Atualizar versão exige nova linha nesta tabela, novo SHA-256 e teste de
  regressão na interface.
- Nada aqui pode receber dados pessoais: as bibliotecas rodam no navegador
  local, sem telemetria.

## Verificação

```powershell
Get-FileHash web\vendor\* -Algorithm SHA256 | Format-Table Hash, Path
```

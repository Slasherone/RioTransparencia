import { api } from '../api.js';
import { routeHref } from '../state.js';
import {
  createAsyncPanel,
  filterContext,
  icon,
  pageHeader,
  provenanceDetails,
} from '../ui.js';
import {
  competenciaLabel,
  dateOnly,
  escapeAttr,
  escapeHtml,
  money,
  nInt,
  truncate,
} from '../utils.js';

const CONFIANCA = {
  alta: { label: 'confiança alta', variant: 'ok' },
  media_alta: { label: 'confiança média-alta', variant: 'ok' },
  media: { label: 'confiança média', variant: 'warn' },
  baixa: { label: 'confiança baixa', variant: 'danger' },
};

function confiancaInfo(confianca) {
  return CONFIANCA[String(confianca ?? '').toLowerCase()] ?? {
    label: `confiança ${confianca ?? 'não declarada'}`,
    variant: 'neutral',
  };
}

function confiancaBadge(confianca) {
  const info = confiancaInfo(confianca);
  return `<span class="badge badge-${info.variant}">${escapeHtml(info.label)}</span>`;
}

function confiancaLabel(confianca) {
  return confiancaInfo(confianca).label.replace(/^confiança /, '');
}

function bucketCard({ variant, valor, titulo, detalhe }) {
  return `<article class="bucket-card bucket-${variant}">
    <div class="bucket-top">
      <span class="bucket-dot" aria-hidden="true"></span>
      <span class="bucket-title">${escapeHtml(titulo)}</span>
    </div>
    <div class="bucket-value">${nInt(valor)}</div>
    <p class="bucket-detail">${escapeHtml(detalhe)}</p>
  </article>`;
}

export function render(ctx) {
  const { el, filters } = ctx;
  const competencia = filters?.competencia ?? '';
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';

  el.innerHTML = pageHeader({
    eyebrow: 'Análise',
    title: 'Teto constitucional',
    description: 'Comparação indicativa entre o valor bruto e o subsídio do Prefeito vigente na competência. A fonte não informa quais parcelas entram no teto: nenhuma classificação aqui é conclusão jurídica.',
    iconName: 'shield',
    actions: `<a class="btn btn-sm" href="${routeHref('supersalarios')}" data-nav>${icon('coins', 'icon icon-sm')} Supersalários</a>
      <a class="btn btn-sm" href="${routeHref('metodologia')}" data-nav>${icon('book', 'icon icon-sm')} Metodologia</a>`,
  }) + filterContext(filters, {
    note: 'Teto aplicado por tabela de vigência, conforme a competência; nunca um valor único para todo o histórico.',
  });

  if (!competencia) {
    el.innerHTML += `<section class="panel"><div class="empty-state">
      <span class="state-icon">${icon('clock')}</span>
      <p class="state-title">Selecione uma competência</p>
      <p class="state-detail">A comparação com o teto exige uma competência e um conjunto de folha.</p>
    </div></section>`;
    return undefined;
  }

  el.innerHTML += '<div data-region="teto"></div>';
  const region = el.querySelector('[data-region="teto"]');
  let disposePanel = null;

  disposePanel = createAsyncPanel(region, {
    skeleton: 'cards',
    delay: 1000,
    unavailableOn404: true,
    loadingText: 'Consultando teto vigente e classificação indicativa…',
    load: () => api.getAnalyticsTeto({ competencia, conjunto }),
    render: (target, data) => {
      const teto = data.teto && typeof data.teto === 'object' ? data.teto : {};
      const classificacao = data.classificacao && typeof data.classificacao === 'object' ? data.classificacao : {};
      const porTipo = Array.isArray(data.por_tipo) ? data.por_tipo : [];
      const total = Number(classificacao.total ?? 0);
      const presumido = Boolean(teto.valor_presumido);

      target.innerHTML = `
        <div class="grid grid-main-side">
          <section class="panel teto-card">
            <div class="panel-head">
              <div class="panel-title">${icon('scale', 'icon icon-sm')} Teto municipal aplicável
                <span class="panel-sub">${escapeHtml(competencia)} · ${escapeHtml(competenciaLabel(competencia))}</span>
              </div>
            </div>
            <div class="panel-body">
              <div class="teto-value">${money(teto.valor)}</div>
              <div class="teto-badges">
                ${presumido ? `<span class="badge badge-presumido"><span class="dot" aria-hidden="true"></span>valor presumido</span>` : ''}
                ${confiancaBadge(teto.confianca)}
                <span class="badge badge-neutral">base: ${escapeHtml(data.base_utilizada ?? 'valor_bruto')}</span>
              </div>
              <dl class="metric-list" style="margin-top:16px">
                <div class="metric-item"><dt>Norma</dt><dd>${escapeHtml(teto.norma ?? '—')}</dd></div>
                <div class="metric-item"><dt>Vigência</dt><dd>${escapeHtml(dateOnly(teto.vigencia_inicio))} — ${teto.vigencia_fim ? escapeHtml(dateOnly(teto.vigencia_fim)) : 'em aberto'}</dd></div>
                <div class="metric-item"><dt>Confiança declarada</dt><dd>${escapeHtml(confiancaLabel(teto.confianca))}</dd></div>
                <div class="metric-item"><dt>Valor presumido</dt><dd>${presumido ? 'sim' : 'não'}</dd></div>
                <div class="metric-item"><dt>Registros classificados</dt><dd>${nInt(total)}</dd></div>
              </dl>
              <p class="analytics-note" style="margin-top:12px">
                O teto é aplicado pelo valor vigente no <strong>último dia da competência</strong>. Meses em que uma nova norma entrou em vigor são ambíguos no grão mensal da fonte; nesses casos, a data de referência fica registrada no envelope.
              </p>
            </div>
          </section>

          <section class="panel">
            <div class="panel-head">
              <div class="panel-title">${icon('info', 'icon icon-sm')} Como ler a classificação</div>
            </div>
            <div class="panel-body">
              ${presumido ? `<div class="callout callout-warn" style="margin-bottom:12px">
                ${icon('alert', 'icon icon-sm')}
                <span><strong>Valor presumido.</strong> Não foi localizada norma nova para 2026; o valor vigente é repetido de 2025 e a confiança é média. Trate o resultado como referência, não como valor normativo confirmado.</span>
              </div>` : ''}
              <div class="callout callout-warn">
                ${icon('alert', 'icon icon-sm')}
                <span><strong>A fonte não informa quais parcelas considera.</strong> Ela publica apenas bruto e descontos; não há composição por verba. A comparação usa <strong>valor bruto</strong> e é <strong>indicativa</strong> — nunca conclusão jurídica nem prova de irregularidade.</span>
              </div>
              <div class="callout callout-neutral" style="margin-top:10px">
                ${icon('info', 'icon icon-sm')}
                <span><strong>DESCONTOS EXCEDENTE DE TETO</strong> é um desconto reportado pela fonte, não o teto constitucional. Um sinal de desconto não confirma extrapolação, e a ausência dele não afasta a possibilidade de parcelas fora do limite.</span>
              </div>
              <div style="margin-top:12px">${provenanceDetails(data.envelope, data.avisos)}</div>
            </div>
          </section>
        </div>

        <section class="panel" style="margin-top:14px">
          <div class="panel-head">
            <div class="panel-title">${icon('layers', 'icon icon-sm')} Classificação indicativa
              <span class="panel-sub">categorias podem se sobrepor</span>
            </div>
          </div>
          <div class="panel-body">
            <div class="bucket-grid">
              ${bucketCard({
                variant: 'danger',
                valor: classificacao.acima_do_teto,
                titulo: 'Acima do teto',
                detalhe: `Valor bruto maior que ${money(teto.valor)}.`,
              })}
              ${bucketCard({
                variant: 'warn',
                valor: classificacao.com_desconto_excedente_teto,
                titulo: 'Com desconto excedente',
                detalhe: 'A fonte reportou DESCONTOS EXCEDENTE DE TETO > 0.',
              })}
              ${bucketCard({
                variant: 'info',
                valor: classificacao.acima_e_com_desconto,
                titulo: 'Acima e com desconto',
                detalhe: 'Interseção dos dois sinais. Já está incluído nas duas contagens acima.',
              })}
              ${bucketCard({
                variant: 'ok',
                valor: classificacao.dentro,
                titulo: 'Dentro',
                detalhe: 'Nem acima do teto nem com desconto excedente reportado.',
              })}
            </div>
            <div class="callout callout-neutral" style="margin-top:12px">
              ${icon('info', 'icon icon-sm')}
              <span><strong>As categorias se sobrepõem e não devem ser somadas.</strong> "Acima" e "com desconto" são contagens independentes; ${nInt(classificacao.acima_e_com_desconto)} registros aparecem nas duas. "Dentro" é o complemento (nem acima, nem com desconto excedente). Total: ${nInt(total)} registros.</span>
            </div>
            <p class="analytics-note" style="margin-top:8px">
              A interface não recalcula percentuais: as contagens são exatamente as devolvidas pela API para o conjunto declarado.
            </p>
          </div>
        </section>

        <section class="panel" style="margin-top:14px">
          <div class="panel-head">
            <div class="panel-title">${icon('layers', 'icon icon-sm')} Por tipo de folha</div>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th scope="col">Tipo de folha</th>
                  <th scope="col" class="num">Registros</th>
                  <th scope="col" class="num">Acima do teto</th>
                  <th scope="col" class="num">Com desconto excedente</th>
                  <th scope="col" class="num">Dentro</th>
                </tr>
              </thead>
              <tbody>
                ${porTipo.length ? porTipo.map((tipo) => `<tr>
                  <td class="mono strong" title="${escapeAttr(tipo.tipo_folha ?? '')}">${escapeHtml(truncate(tipo.tipo_folha ?? '—', 44))}</td>
                  <td class="num">${nInt(tipo.registros)}</td>
                  <td class="num">${nInt(tipo.acima_do_teto)}</td>
                  <td class="num">${nInt(tipo.com_desconto_excedente_teto)}</td>
                  <td class="num">${nInt(tipo.dentro)}</td>
                </tr>`).join('') : `<tr><td colspan="5" style="padding:16px;color:var(--text-mute)">Nenhum tipo retornado.</td></tr>`}
              </tbody>
            </table>
          </div>
          <div class="panel-foot">
            <span>${nInt(total)} registros · teto ${money(teto.valor)} · vigência ${escapeHtml(dateOnly(teto.vigencia_inicio))}${teto.vigencia_fim ? ` a ${escapeHtml(dateOnly(teto.vigencia_fim))}` : ' em diante'}</span>
            <span class="mono">GET /api/analytics/teto</span>
          </div>
        </section>`;
    },
  });

  return () => {
    disposePanel?.();
  };
}

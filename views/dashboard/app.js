/**
 * 修仙世界 · AstrBot v4.30 内嵌管理面板
 * 纯原生 ES Module 单页应用，通过 window.AstrBotPluginView 与插件后端通信。
 */

const bridge = window.AstrBotPluginView || window.AstrBotPluginPage;
const appEl = document.getElementById('app');
const noticesEl = document.getElementById('notices');
const modalRoot = document.getElementById('modal-root');

const ICONS = {
  dashboard: 'M13,3V9H21V3M13,21H21V11H13M3,21H11V15H3M3,13H11V3H3V13Z',
  users: 'M16,13C15.71,13 15.38,13 15.03,13.05C16.19,13.89 17,15 17,16.5V19H23V16.5C23,14.17 18.33,13 16,13M8,13C5.67,13 1,14.17 1,16.5V19H15V16.5C15,14.17 10.33,13 8,13M8,11A3,3 0 0,0 11,8A3,3 0 0,0 8,5A3,3 0 0,0 5,8A3,3 0 0,0 8,11M16,11A3,3 0 0,0 19,8A3,3 0 0,0 16,5A3,3 0 0,0 13,8A3,3 0 0,0 16,11Z',
  shop: 'M18.36,9L18.96,12H5.04L5.64,9H18.36M20,4H4V6H20V4M20,7H4L3,12V14H4V20H14V14H18V20H20V14H21V12L20,7M6,18V14H12V18H6Z',
  farm: 'M17,8C8,10 5.9,16.17 3.82,21.34L5.71,22L6.66,19.7C7.14,19.87 7.64,20 8,20C19,20 22,3 22,3C21,5 14,5.25 9,6.25C4,7.25 2,11.5 2,13.5C2,15.5 3.75,17.25 3.75,17.25C7,8 17,8 17,8Z',
  map: 'M15,19L9,16.89V5L15,7.11M20.5,3C20.44,3 20.39,3 20.34,3L15,5.1L9,3L3.36,4.9C3.15,4.97 3,5.15 3,5.38V20.5A0.5,0.5 0 0,0 3.5,21C3.55,21 3.61,21 3.66,21L9,18.9L15,21L20.64,19.1C20.85,19 21,18.85 21,18.62V3.5A0.5,0.5 0 0,0 20.5,3Z',
  book: 'M18,22A2,2 0 0,0 20,20V4C20,2.89 19.1,2 18,2H12V9L9.5,7.5L7,9V2H6A2,2 0 0,0 4,4V20A2,2 0 0,0 6,22H18Z',
  trophy: 'M18,2C17.1,2 16,3 16,4H8C8,3 6.9,2 6,2H2V11C2,12 3,13 4,13H6.2C6.6,15 7.9,16.7 11,17V19.08C8,19.54 8,22 8,22H16C16,22 16,19.54 13,19.08V17C16.1,16.7 17.4,15 17.8,13H20C21,13 22,12 22,11V2H18M6,11H4V4H6V11M20,11H18V4H20V11Z',
  broadcast: 'M12,8H4A2,2 0 0,0 2,10V14A2,2 0 0,0 4,16H5V20A1,1 0 0,0 6,21H8A1,1 0 0,0 9,20V16H12L17,20V4L12,8M21.5,12C21.5,13.71 20.54,15.26 19,16V8C20.53,8.75 21.5,10.3 21.5,12Z',
  refresh: 'M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z',
  plus: 'M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z',
  back: 'M20,11V13H8L13.5,18.5L12.08,19.92L4.16,12L12.08,4.08L13.5,5.5L8,11H20Z',
  close: 'M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z',
  chevron: 'M7.41,8.58L12,13.17L16.59,8.58L18,10L12,16L6,10L7.41,8.58Z',
};

const NAV = [
  { group: '核心管理' },
  { id: 'overview', label: '总览', icon: 'dashboard' },
  { id: 'players', label: '修士管理', icon: 'users' },
  { id: 'shop', label: '三阁商店', icon: 'shop' },
  { group: '玩法与社交' },
  { id: 'farm', label: '随身灵田', icon: 'farm' },
  { id: 'adventure', label: '历练系统', icon: 'map' },
  { id: 'rankings', label: '排行榜', icon: 'trophy' },
  { group: '数据与运维' },
  { id: 'catalog', label: '图鉴配方', icon: 'book' },
  { id: 'broadcast', label: '全服操作', icon: 'broadcast' },
];

const state = {
  meta: null,
  tab: 'overview',
  subview: null, // { type: 'inventory', userId }
  playersQuery: { page: 1, page_size: 15, search: '', cultivation_type: '', sort_by: 'level' },
  shopTab: 'pill_pavilion',
  farmTab: 'players',
  catalogTab: 'pills',
  catalogSearch: '',
  rankKind: '境界',
  data: {},
  fatal: null,
};

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function icon(name) {
  return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[name] || ''}"/></svg>`;
}

function fmtNum(n) {
  return Number(n || 0).toLocaleString('zh-CN');
}

function fmtDur(sec) {
  sec = Math.max(0, Math.floor(Number(sec || 0)));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  if (h > 0) return `${h}时${m}分`;
  if (m > 0) return `${m}分${s}秒`;
  return `${s}秒`;
}

function cleanParams(params = {}) {
  const out = {};
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') out[k] = String(v);
  }
  return out;
}

const get = (endpoint, params = {}) => bridge.apiGet(endpoint, cleanParams(params));
const post = (endpoint, body = {}) => bridge.apiPost(endpoint, body);

function notify(message, type = 'success') {
  const el = document.createElement('div');
  el.className = `notice ${type}`;
  el.textContent = message;
  noticesEl.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

/* ==================== 自绘下拉菜单（保留原生 select） ==================== */
let openSelectMenu = null;
function closeSelectMenu() {
  if (!openSelectMenu) return;
  openSelectMenu.menu.remove();
  openSelectMenu.trigger.classList.remove('open');
  openSelectMenu = null;
}

function enhanceSelects(root = document) {
  root.querySelectorAll('select:not(.native)').forEach(sel => {
    const wrap = document.createElement('div');
    wrap.className = 'select';
    sel.parentNode.insertBefore(wrap, sel);
    sel.classList.add('native');
    wrap.appendChild(sel);

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = 'select-trigger';
    const valSpan = document.createElement('span');
    valSpan.className = 'select-value';
    trigger.appendChild(valSpan);
    trigger.insertAdjacentHTML('beforeend', icon('chevron'));
    wrap.appendChild(trigger);

    const syncLabel = () => {
      const opt = sel.options[sel.selectedIndex];
      valSpan.textContent = opt ? opt.textContent : '';
    };
    syncLabel();
    sel.addEventListener('change', syncLabel);

    trigger.addEventListener('click', e => {
      e.stopPropagation();
      if (openSelectMenu && openSelectMenu.trigger === trigger) {
        closeSelectMenu();
        return;
      }
      closeSelectMenu();
      const menu = document.createElement('div');
      menu.className = 'select-menu';
      Array.from(sel.options).forEach((opt, idx) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = `select-option${idx === sel.selectedIndex ? ' selected' : ''}`;
        btn.textContent = opt.textContent;
        btn.addEventListener('click', () => {
          sel.selectedIndex = idx;
          syncLabel();
          sel.dispatchEvent(new Event('change', { bubbles: true }));
          closeSelectMenu();
        });
        menu.appendChild(btn);
      });
      document.body.appendChild(menu);
      const rect = trigger.getBoundingClientRect();
      menu.style.minWidth = `${rect.width}px`;
      menu.style.left = `${Math.min(rect.left, window.innerWidth - menu.offsetWidth - 8)}px`;
      const spaceBelow = window.innerHeight - rect.bottom - 12;
      if (spaceBelow < Math.min(260, menu.offsetHeight) && rect.top > spaceBelow) {
        menu.style.top = `${Math.max(8, rect.top - menu.offsetHeight - 4)}px`;
      } else {
        menu.style.top = `${rect.bottom + 4}px`;
      }
      trigger.classList.add('open');
      openSelectMenu = { menu, trigger };
    });
  });
}

document.addEventListener('click', closeSelectMenu);
window.addEventListener('resize', closeSelectMenu);
window.addEventListener('scroll', e => {
  if (openSelectMenu && e.target !== openSelectMenu.menu && !openSelectMenu.menu.contains(e.target)) {
    closeSelectMenu();
  }
}, true);

/* ==================== 弹窗与二次确认 ==================== */
function closeModal() {
  closeSelectMenu();
  modalRoot.innerHTML = '';
}

function openDialog({ title, subtitle = '', bodyHtml, submitLabel = '保存', wide = false, onSubmit }) {
  closeSelectMenu();
  modalRoot.innerHTML = `
    <div class="modal-backdrop" id="modal-backdrop">
      <div class="modal${wide ? ' wide' : ''}" role="dialog" aria-modal="true">
        <div class="modal-head">
          <div>
            <h3>${esc(title)}</h3>
            ${subtitle ? `<p>${esc(subtitle)}</p>` : ''}
          </div>
          <button type="button" class="modal-close" data-close-modal aria-label="关闭">${icon('close')}</button>
        </div>
        <form id="modal-form">
          ${bodyHtml}
          <div class="inline-error" id="modal-error"></div>
          <div class="modal-actions">
            <button type="button" class="btn text" data-close-modal>取消</button>
            ${onSubmit ? `<button type="submit" class="btn primary">${esc(submitLabel)}</button>` : ''}
          </div>
        </form>
      </div>
    </div>`;

  const backdrop = document.getElementById('modal-backdrop');
  backdrop.addEventListener('click', e => {
    if (e.target === backdrop || e.target.closest('[data-close-modal]')) closeModal();
  });
  enhanceSelects(backdrop);

  const form = document.getElementById('modal-form');
  if (onSubmit) {
    form.addEventListener('submit', async e => {
      e.preventDefault();
      const errEl = document.getElementById('modal-error');
      errEl.textContent = '';
      const submitBtn = form.querySelector('button[type="submit"]');
      submitBtn.disabled = true;
      try {
        await onSubmit(new FormData(form), form);
        closeModal();
      } catch (err) {
        errEl.textContent = err?.message || String(err);
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    });
  }
}

function confirmAction({ title, message, confirmLabel = '确认执行', onConfirm }) {
  openDialog({
    title,
    bodyHtml: `<div class="modal-warning">${esc(message)}</div>`,
    submitLabel: confirmLabel,
    onSubmit: async () => {
      await onConfirm();
    },
  });
}

document.addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    if (openSelectMenu) closeSelectMenu();
    else if (modalRoot.innerHTML) closeModal();
  }
});

/* ==================== 数据加载 ==================== */
async function loadCurrentView() {
  if (state.subview?.type === 'inventory') {
    state.data.inventory = await get('players/inventory', { user_id: state.subview.userId });
    return;
  }
  switch (state.tab) {
    case 'overview':
      state.data.overview = await get('overview');
      break;
    case 'players': {
      let res = await get('players', state.playersQuery);
      const maxPage = Math.max(1, Math.ceil((res.total || 0) / (res.page_size || 15)));
      if (state.playersQuery.page > maxPage) {
        state.playersQuery.page = maxPage;
        res = await get('players', state.playersQuery);
      }
      state.data.players = res;
      break;
    }
    case 'shop':
      state.data.shop = await get('shop');
      break;
    case 'farm':
      state.data.farm = await get('farm');
      break;
    case 'adventure':
      state.data.adventure = await get('adventure');
      break;
    case 'catalog':
      state.data.catalog = await get('catalog', { tab: state.catalogTab, search: state.catalogSearch });
      break;
    case 'rankings':
      state.data.rankings = await get('rankings', { kind: state.rankKind, limit: 30 });
      break;
    case 'broadcast':
      break;
  }
}

async function refresh() {
  try {
    await loadCurrentView();
    render();
  } catch (err) {
    notify(err?.message || '加载数据失败', 'error');
  }
}

/* ==================== 页面渲染 ==================== */
function renderSidebar() {
  const navHtml = NAV.map(item => {
    if (item.group) return `<div class="nav-label">${esc(item.group)}</div>`;
    const active = !state.subview && state.tab === item.id;
    return `<button type="button" class="tab${active ? ' active' : ''}" data-nav="${item.id}">${icon(item.icon)}<span>${esc(item.label)}</span></button>`;
  }).join('');

  return `
    <aside class="sidebar">
      <div class="brand">
        <img src="./logo.png?v=1.2.0" alt="修仙世界" />
        <div>
          <strong>修仙世界</strong>
          <span>管理控制台</span>
        </div>
      </div>
      <nav class="nav">${navHtml}</nav>
      <div class="sidebar-foot">v${esc(state.meta?.version || '1.2.0')}</div>
    </aside>`;
}

function renderOverview() {
  const ov = state.data.overview || {};
  const m = ov.metrics || {};
  const shops = ov.shops || [];
  const topLv = ov.top_level || [];
  const topSteal = ov.top_steal || [];

  return `
    <div class="page-head">
      <div><h2>总览</h2><p>实时掌握修士活跃、三阁货架、随身灵田与历练状态。</p></div>
      <div class="page-actions">
        <button class="btn tonal" data-action="refresh-all-shops">${icon('refresh')}刷新三阁</button>
        <button class="btn primary" data-action="reload">${icon('refresh')}刷新数据</button>
      </div>
    </div>
    <div class="stack">
      <div class="grid metrics">
        <div class="metric"><span>入道修士</span><strong>${fmtNum(m.player_count)}</strong><small>闭关 ${fmtNum(m.cultivating_count)} ｜ 历练 ${fmtNum(m.adventuring_count)}</small></div>
        <div class="metric"><span>全服灵石总量</span><strong>${fmtNum(m.total_gold)}</strong><small>所有修士持有灵石之和</small></div>
        <div class="metric"><span>随身灵田</span><strong>${fmtNum(m.planted_plots)} / ${fmtNum(m.total_plots)}</strong><small>当前已成熟待收：${fmtNum(m.mature_plots)} 块</small></div>
        <div class="metric"><span>群聊偷菜战绩</span><strong>${fmtNum(m.total_steals)}</strong><small>累计顺手牵羊成功次数</small></div>
      </div>

      <div class="grid two">
        <div class="panel list-card">
          <div class="panel-head"><div><h3>三阁货架状态</h3><p>丹阁 / 器阁 / 百宝阁自动定时刷新</p></div><button class="btn text" data-nav="shop">前往管理</button></div>
          ${shops.map(s => `
            <div class="row">
              <div><h4>${esc(s.name)}</h4><p>上架 ${s.item_count} 种商品 ｜ 总库存 ${s.total_stock}</p></div>
              <span class="badge">距刷新 ${fmtDur(s.next_refresh_in)}</span>
            </div>`).join('') || '<div class="empty">暂无商店数据</div>'}
        </div>

        <div class="panel list-card">
          <div class="panel-head"><div><h3>快捷入口</h3><p>常用运维与全服操作</p></div></div>
          <div class="row"><div><h4>新增 / 编辑修士</h4><p>查看属性、修改境界或补发储物戒物品</p></div><button class="btn tonal" data-nav="players">修士管理</button></div>
          <div class="row"><div><h4>药园地块与催熟</h4><p>查看群友灵田种植与被偷记录</p></div><button class="btn tonal" data-nav="farm">随身灵田</button></div>
          <div class="row"><div><h4>全服发福利 / 维护</h4><p>全服发灵石、丹药或清理过期请求</p></div><button class="btn tonal" data-nav="broadcast">全服操作</button></div>
        </div>
      </div>

      <div class="grid two">
        <div class="panel list-card">
          <div class="panel-head"><div><h3>境界榜 Top 5</h3></div><button class="btn text" data-nav="rankings">查看完整榜单</button></div>
          ${topLv.map(r => `
            <div class="row">
              <div><h4>#${r.rank} ${esc(r.user_name)}</h4><p>${esc(r.level_name)} · ${esc(r.cultivation_type)}</p></div>
              <span class="badge good">修为 ${fmtNum(r.experience)}</span>
            </div>`).join('') || '<div class="empty">暂无修士入榜</div>'}
        </div>

        <div class="panel list-card">
          <div class="panel-head"><div><h3>偷菜妙手榜 Top 5</h3></div><button class="btn text" data-nav="farm">查看灵田</button></div>
          ${topSteal.map(r => `
            <div class="row">
              <div><h4>#${r.rank} ${esc(r.user_name)}</h4><p>浇水 ${r.water_help} 次 · ${r.unlocked_plots} 块地</p></div>
              <span class="badge warn">偷菜 ${r.steal_success} 次</span>
            </div>`).join('') || '<div class="empty">暂无偷菜记录</div>'}
        </div>
      </div>
    </div>`;
}

function renderPlayers() {
  const res = state.data.players || { items: [], total: 0, page: 1, page_size: 15 };
  const totalPages = Math.max(1, Math.ceil(res.total / res.page_size));
  const q = state.playersQuery;

  return `
    <div class="page-head">
      <div><h2>修士管理</h2><p>共 ${fmtNum(res.total)} 名入道修士，可查看详情、编辑属性、调整灵石修为与管理背包。</p></div>
      <div class="page-actions">
        <button class="btn primary" data-action="create-player">${icon('plus')}新建修士</button>
      </div>
    </div>
    <div class="panel">
      <div class="toolbar">
        <input class="grow" id="p-search" placeholder="搜索道号 / 用户 ID / 灵根…" value="${esc(q.search)}" />
        <select id="p-type">
          <option value="">全部路线</option>
          <option value="灵修"${q.cultivation_type === '灵修' ? ' selected' : ''}>灵修</option>
          <option value="体修"${q.cultivation_type === '体修' ? ' selected' : ''}>体修</option>
        </select>
        <select id="p-sort">
          <option value="level"${q.sort_by === 'level' ? ' selected' : ''}>按境界排序</option>
          <option value="gold"${q.sort_by === 'gold' ? ' selected' : ''}>按灵石排序</option>
          <option value="exp"${q.sort_by === 'exp' ? ' selected' : ''}>按修为排序</option>
          <option value="name"${q.sort_by === 'name' ? ' selected' : ''}>按道号排序</option>
        </select>
        <button class="btn tonal" id="p-search-btn">查询</button>
      </div>

      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>修士</th><th>路线与灵根</th><th>境界</th><th>状态</th>
              <th class="num">修为</th><th class="num">灵石</th><th class="num">战力</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            ${res.items.map(u => `
              <tr>
                <td><strong>${esc(u.user_name)}</strong><span class="cell-sub code">${esc(u.user_id)}</span></td>
                <td>${esc(u.cultivation_type)}<span class="cell-sub">${esc(u.spiritual_root)}</span></td>
                <td><span class="badge">${u.ascension ? esc(u.ascension + '转·') : ''}${esc(u.level_name)}</span></td>
                <td><span class="badge ${u.state === '空闲' ? 'off' : 'good'}">${esc(u.state)}</span></td>
                <td class="num">${fmtNum(u.experience)}</td>
                <td class="num">${fmtNum(u.gold)}</td>
                <td class="num">${fmtNum(u.power)}</td>
                <td class="row-actions">
                  <button data-action="edit-player" data-id="${esc(u.user_id)}">编辑</button>
                  <button data-action="adjust-player" data-id="${esc(u.user_id)}" data-name="${esc(u.user_name)}">调资源</button>
                  <button data-action="open-inventory" data-id="${esc(u.user_id)}">背包</button>
                  <button class="danger-text" data-action="delete-player" data-id="${esc(u.user_id)}" data-name="${esc(u.user_name)}">删除</button>
                </td>
              </tr>`).join('') || '<tr><td colspan="8" class="empty">暂无符合条件的修士</td></tr>'}
          </tbody>
        </table>
      </div>

      <div class="pagination">
        <span>第 ${res.page} / ${totalPages} 页（共 ${res.total} 条）</span>
        <button class="btn text" data-page="${res.page - 1}" ${res.page <= 1 ? 'disabled' : ''}>上一页</button>
        <button class="btn text" data-page="${res.page + 1}" ${res.page >= totalPages ? 'disabled' : ''}>下一页</button>
      </div>
    </div>`;
}

function renderPlayerInventory() {
  const inv = state.data.inventory || { ring_items: [], pills: [], equipment: {} };
  const eq = inv.equipment || {};
  return `
    <button class="back" data-action="back-players">${icon('back')}返回修士列表</button>
    <div class="page-head">
      <div><h2>${esc(inv.user_name)} 的背包与丹药</h2><p>ID: ${esc(inv.user_id)} ｜ 储物戒：${esc(inv.storage_ring)}（${inv.ring_items.length}/${inv.capacity} 格）</p></div>
      <div class="page-actions">
        <button class="btn primary" data-action="inv-add" data-id="${esc(inv.user_id)}">${icon('plus')}发放物品/丹药</button>
      </div>
    </div>
    <div class="stack">
      <div class="panel">
        <h3>当前装备栏</h3>
        <dl class="info-grid">
          <div><dt>兵器</dt><dd>${esc(eq.weapon || '未装备')}</dd></div>
          <div><dt>防具</dt><dd>${esc(eq.armor || '未装备')}</dd></div>
          <div><dt>主修心法</dt><dd>${esc(eq.main_technique || '未装备')}</dd></div>
          <div><dt>辅修功法</dt><dd>${esc((eq.techniques || []).join('、') || '未装备')}</dd></div>
        </dl>
      </div>
      <div class="grid two">
        <div class="panel">
          <h3>储物戒物品（${inv.ring_items.length} 种）</h3>
          <div class="table-wrap">
            <table class="table">
              <thead><tr><th>名称</th><th>分类</th><th class="num">数量</th><th>操作</th></tr></thead>
              <tbody>
                ${inv.ring_items.map(it => `
                  <tr>
                    <td><strong>${esc(it.name)}</strong></td>
                    <td><span class="badge off">${esc(it.category)}</span></td>
                    <td class="num">${fmtNum(it.count)}</td>
                    <td class="row-actions"><button class="danger-text" data-action="inv-remove" data-bucket="ring" data-id="${esc(inv.user_id)}" data-name="${esc(it.name)}" data-count="${it.count}">移除</button></td>
                  </tr>`).join('') || '<tr><td colspan="4" class="empty">储物戒空空如也</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>
        <div class="panel">
          <h3>丹药背包（${inv.pills.length} 种）</h3>
          <div class="table-wrap">
            <table class="table">
              <thead><tr><th>丹药</th><th>品级</th><th class="num">数量</th><th>操作</th></tr></thead>
              <tbody>
                ${inv.pills.map(it => `
                  <tr>
                    <td><strong>${esc(it.name)}</strong></td>
                    <td><span class="badge">${esc(it.rank)}</span></td>
                    <td class="num">${fmtNum(it.count)}</td>
                    <td class="row-actions"><button class="danger-text" data-action="inv-remove" data-bucket="pill" data-id="${esc(inv.user_id)}" data-name="${esc(it.name)}" data-count="${it.count}">移除</button></td>
                  </tr>`).join('') || '<tr><td colspan="4" class="empty">丹药背包为空</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>`;
}

function renderShop() {
  const pavs = state.data.shop?.pavilions || [];
  const cur = pavs.find(p => p.shop_id === state.shopTab) || pavs[0] || { items: [], name: '丹阁', shop_id: 'pill_pavilion', next_refresh_in: 0 };

  return `
    <div class="page-head">
      <div><h2>三阁商店</h2><p>查看丹阁、器阁、百宝阁当前货架，可手动调价、改库存、上下架或立即刷新。</p></div>
      <div class="page-actions">
        <button class="btn tonal" data-action="shop-add-item" data-shop="${esc(cur.shop_id)}">${icon('plus')}临时上架</button>
        <button class="btn tonal" data-action="refresh-one-shop" data-shop="${esc(cur.shop_id)}">${icon('refresh')}刷新当前阁</button>
        <button class="btn primary" data-action="refresh-all-shops">${icon('refresh')}刷新全部三阁</button>
      </div>
    </div>
    <div class="panel">
      <div class="subtabs">
        ${pavs.map(p => `<button class="subtab${p.shop_id === cur.shop_id ? ' active' : ''}" data-shop-tab="${p.shop_id}">${esc(p.name)}（${p.items.length}）</button>`).join('')}
      </div>
      <div class="toolbar">
        <span class="muted">当前货架：<strong>${esc(cur.name)}</strong> ｜ 距自动刷新还有 ${fmtDur(cur.next_refresh_in)}</span>
      </div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>商品</th><th>品级</th><th>分类</th><th class="num">售价（灵石）</th><th class="num">折扣</th><th class="num">库存</th><th>操作</th></tr></thead>
          <tbody>
            ${cur.items.map(it => `
              <tr>
                <td><strong>${esc(it.name)}</strong><span class="cell-sub">${esc(it.description || '')}</span></td>
                <td><span class="badge">${esc(it.rank)}</span></td>
                <td>${esc(it.category)}</td>
                <td class="num">${fmtNum(it.price)}</td>
                <td class="num">${(Number(it.discount || 1) * 10).toFixed(1)}折</td>
                <td class="num">${fmtNum(it.stock)}</td>
                <td class="row-actions">
                  <button data-action="shop-edit-item" data-shop="${esc(cur.shop_id)}" data-name="${esc(it.name)}" data-price="${it.price}" data-stock="${it.stock}">调价/库存</button>
                  <button class="danger-text" data-action="shop-del-item" data-shop="${esc(cur.shop_id)}" data-name="${esc(it.name)}">下架</button>
                </td>
              </tr>`).join('') || '<tr><td colspan="7" class="empty">当前货架为空</td></tr>'}
          </tbody>
        </table>
      </div>
    </div>`;
}

function renderFarm() {
  const data = state.data.farm || { farms: [], seeds: [], soil_levels: [] };
  return `
    <div class="page-head">
      <div><h2>随身灵田</h2><p>独立随身药园系统：查看群友地块种植、偷菜战绩，支持管理开垦数、灵土品级与一键催熟。</p></div>
    </div>
    <div class="panel">
      <div class="subtabs">
        <button class="subtab${state.farmTab === 'players' ? ' active' : ''}" data-farm-tab="players">修士药园（${data.farms.length}）</button>
        <button class="subtab${state.farmTab === 'seeds' ? ' active' : ''}" data-farm-tab="seeds">种子与灵草产出</button>
        <button class="subtab${state.farmTab === 'soils' ? ' active' : ''}" data-farm-tab="soils">灵土与开垦表</button>
      </div>
      ${state.farmTab === 'players' ? `
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>修士</th><th>灵土品级</th><th class="num">已种/已开垦</th><th class="num">已成熟</th><th class="num">偷菜成功/被抓</th><th class="num">帮浇水</th><th>操作</th></tr></thead>
            <tbody>
              ${data.farms.map(f => `
                <tr>
                  <td><strong>${esc(f.user_name)}</strong><span class="cell-sub code">${esc(f.user_id)}</span></td>
                  <td><span class="badge good">${esc(f.soil_name)}</span></td>
                  <td class="num">${f.planted_count} / ${f.unlocked_plots}</td>
                  <td class="num">${f.mature_count}</td>
                  <td class="num">${f.steal_success_count} / ${f.steal_fail_count}</td>
                  <td class="num">${f.water_help_count}</td>
                  <td class="row-actions">
                    <button data-action="farm-detail" data-id="${esc(f.user_id)}">地块明细</button>
                    <button data-action="farm-edit" data-id="${esc(f.user_id)}" data-name="${esc(f.user_name)}" data-plots="${f.unlocked_plots}" data-soil="${f.soil_level}">管理/催熟</button>
                  </td>
                </tr>`).join('') || '<tr><td colspan="7" class="empty">尚无修士药园数据</td></tr>'}
            </tbody>
          </table>
        </div>` : state.farmTab === 'seeds' ? `
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>种子 / 成药</th><th>变异灵草</th><th class="num">种子价</th><th class="num">成药卖价</th><th class="num">服用修为</th><th class="num">成熟时间</th><th class="num">基础产量</th></tr></thead>
            <tbody>
              ${data.seeds.map(s => `
                <tr>
                  <td><strong>${esc(s.seed_name)}</strong><span class="cell-sub">产出：${esc(s.herb_name)} [${esc(s.rank)}]</span></td>
                  <td>${esc(s.rare_herb_name)}<span class="cell-sub">卖 ${s.rare_sell_price} / 破境+${s.rare_breakthrough_bonus}%</span></td>
                  <td class="num">${fmtNum(s.seed_price)}</td>
                  <td class="num">${fmtNum(s.sell_price)}</td>
                  <td class="num">${fmtNum(s.eat_exp)}</td>
                  <td class="num">${s.grow_minutes}分钟</td>
                  <td class="num">${s.base_yield}株</td>
                </tr>`).join('')}
            </tbody>
          </table>
        </div>` : `
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>灵土等级</th><th class="num">升级费用</th><th class="num">缩短耗时</th><th class="num">额外产量</th><th class="num">变异概率</th><th>说明</th></tr></thead>
            <tbody>
              ${data.soil_levels.map(s => `
                <tr>
                  <td><strong>Lv.${s.level} ${esc(s.name)}</strong></td>
                  <td class="num">${fmtNum(s.upgrade_cost)} 灵石</td>
                  <td class="num">-${Math.round(s.time_reduction * 100)}%</td>
                  <td class="num">+${s.yield_bonus} 株</td>
                  <td class="num">${Math.round(s.mutation_rate * 100)}%</td>
                  <td>${esc(s.description)}</td>
                </tr>`).join('')}
            </tbody>
          </table>
        </div>`}
    </div>`;
}

function renderAdventure() {
  const data = state.data.adventure || { maps: [], active_adventures: [] };
  return `
    <div class="page-head">
      <div><h2>历练系统</h2><p>统一挂机历练：地图越险、行程越长（短/中/长途），奇遇爆极品与遇险减半的概率同步提高。</p></div>
    </div>
    <div class="stack">
      <div class="panel">
        <h3>历练地图与风险概率矩阵</h3>
        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr><th>地图</th><th>危险度</th><th>境界门槛</th><th class="num">基础每分收益</th><th>短途（奇遇/遇险）</th><th>中途（奇遇/遇险）</th><th>长途（奇遇/遇险）</th></tr>
            </thead>
            <tbody>
              ${data.maps.map(m => {
                const p = m.probabilities || {};
                const cell = k => p[k] ? `${p[k].minutes}分｜<span class="badge good">${Math.round(p[k].encounter_rate*100)}%</span> / <span class="badge bad">${Math.round(p[k].danger_rate*100)}%</span>` : '-';
                return `
                  <tr>
                    <td><strong>${m.id}. ${esc(m.name)}</strong><span class="cell-sub">${esc(m.description)}</span></td>
                    <td><span class="badge warn">${esc(m.danger_label)}</span></td>
                    <td>${esc(m.required_level_name)}</td>
                    <td class="num">${m.base_exp_per_min}修 / ${m.base_gold_per_min}石</td>
                    <td class="nowrap">${cell('short')}</td>
                    <td class="nowrap">${cell('medium')}</td>
                    <td class="nowrap">${cell('long')}</td>
                  </tr>`;
              }).join('')}
            </tbody>
          </table>
        </div>
      </div>

      <div class="panel">
        <h3>当前在途历练修士（${data.active_adventures.length} 人）</h3>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>修士</th><th>历练地图</th><th>行程档位</th><th class="num">剩余时间</th><th>操作</th></tr></thead>
            <tbody>
              ${data.active_adventures.map(a => `
                <tr>
                  <td><strong>${esc(a.user_name)}</strong><span class="cell-sub code">${esc(a.user_id)}</span></td>
                  <td>${esc(a.extra_data?.map_name || '-')}</td>
                  <td><span class="badge">${esc(a.extra_data?.duration_name || '-')}</span></td>
                  <td class="num">${a.remaining_seconds <= 0 ? '<span class="badge good">可结算</span>' : fmtDur(a.remaining_seconds)}</td>
                  <td class="row-actions"><button class="danger-text" data-action="adv-cancel" data-id="${esc(a.user_id)}" data-name="${esc(a.user_name)}">强制撤回</button></td>
                </tr>`).join('') || '<tr><td colspan="5" class="empty">当前没有正在历练中的修士</td></tr>'}
            </tbody>
          </table>
        </div>
      </div>
    </div>`;
}

function renderCatalog() {
  const cat = state.data.catalog || { items: [], total: 0 };
  const tabs = [
    ['pills', '丹药库'],
    ['weapons', '兵器库'],
    ['herbs', '灵草与种子'],
    ['recipes', '炼丹配方'],
    ['others', '法宝功法杂物'],
  ];
  return `
    <div class="page-head">
      <div><h2>图鉴与配方</h2><p>共 ${fmtNum(cat.total)} 条词条，方便管理员核对物品名称并精准发放奖励。</p></div>
    </div>
    <div class="panel">
      <div class="subtabs">
        ${tabs.map(([id, label]) => `<button class="subtab${state.catalogTab === id ? ' active' : ''}" data-cat-tab="${id}">${label}</button>`).join('')}
      </div>
      <div class="toolbar">
        <input class="grow" id="cat-search" placeholder="输入名称、品级或描述关键词筛选…" value="${esc(state.catalogSearch)}" />
        <button class="btn tonal" id="cat-search-btn">筛选</button>
      </div>
      <div class="table-wrap">
        <table class="table">
          ${state.catalogTab === 'recipes' ? `
            <thead><tr><th>编号</th><th>成丹</th><th>境界要求</th><th class="num">基础成功率</th><th>消耗材料</th></tr></thead>
            <tbody>${cat.items.map(r => `<tr><td>#${r.id}</td><td><strong>${esc(r.name)}</strong></td><td>${esc(r.level_name)}</td><td class="num">${r.success_rate}%</td><td>${esc(r.materials)}</td></tr>`).join('') || '<tr><td colspan="5" class="empty">无匹配配方</td></tr>'}</tbody>
          ` : state.catalogTab === 'herbs' ? `
            <thead><tr><th>灵草</th><th>种子名</th><th>变异灵草</th><th class="num">种子价</th><th class="num">卖价</th><th class="num">服用修为</th></tr></thead>
            <tbody>${cat.items.map(h => `<tr><td><strong>${esc(h.name)}</strong></td><td>${esc(h.seed_name)}</td><td>${esc(h.rare_herb_name)}</td><td class="num">${fmtNum(h.seed_price)}</td><td class="num">${fmtNum(h.sell_price)}</td><td class="num">${fmtNum(h.eat_exp)}</td></tr>`).join('') || '<tr><td colspan="6" class="empty">无匹配灵草</td></tr>'}</tbody>
          ` : `
            <thead><tr><th>名称</th><th>品级 / 类别</th><th class="num">参考价</th><th>描述</th></tr></thead>
            <tbody>${cat.items.map(it => `<tr><td><strong>${esc(it.name)}</strong></td><td><span class="badge">${esc(it.rank || '')}</span> ${esc(it.category || it.type || it.subtype || '')}</td><td class="num">${fmtNum(it.price)}</td><td>${esc(it.description || '')}</td></tr>`).join('') || '<tr><td colspan="4" class="empty">无匹配词条</td></tr>'}</tbody>
          `}
        </table>
      </div>
    </div>`;
}

function renderRankings() {
  const rows = state.data.rankings?.items || [];
  const kinds = ['境界', '战力', '灵石', '偷菜'];
  const isSteal = state.rankKind === '偷菜';
  return `
    <div class="page-head">
      <div><h2>排行榜</h2><p>实时统计全服境界、综合战力、灵石财富与灵田偷菜妙手。</p></div>
    </div>
    <div class="panel">
      <div class="subtabs">
        ${kinds.map(k => `<button class="subtab${state.rankKind === k ? ' active' : ''}" data-rank-kind="${k}">${k}榜</button>`).join('')}
      </div>
      <div class="table-wrap">
        <table class="table">
          <thead>
            ${isSteal
              ? '<tr><th>名次</th><th>修士</th><th class="num">偷菜成功</th><th class="num">帮浇水</th><th class="num">已开垦地块</th></tr>'
              : '<tr><th>名次</th><th>修士</th><th>境界</th><th class="num">修为</th><th class="num">灵石</th><th class="num">综合战力</th></tr>'}
          </thead>
          <tbody>
            ${rows.map(r => isSteal ? `
              <tr>
                <td><strong>#${r.rank}</strong></td>
                <td>${esc(r.user_name)}<span class="cell-sub code">${esc(r.user_id)}</span></td>
                <td class="num"><strong>${fmtNum(r.steal_success)}</strong></td>
                <td class="num">${fmtNum(r.water_help)}</td>
                <td class="num">${r.unlocked_plots} 块</td>
              </tr>` : `
              <tr>
                <td><strong>#${r.rank}</strong></td>
                <td>${esc(r.user_name)}<span class="cell-sub code">${esc(r.user_id)}</span></td>
                <td><span class="badge">${esc(r.level_name)}</span></td>
                <td class="num">${fmtNum(r.experience)}</td>
                <td class="num">${fmtNum(r.gold)}</td>
                <td class="num"><strong>${fmtNum(r.power)}</strong></td>
              </tr>`).join('') || '<tr><td colspan="6" class="empty">暂无排行数据</td></tr>'}
          </tbody>
        </table>
      </div>
    </div>`;
}

function renderBroadcast() {
  return `
    <div class="page-head">
      <div><h2>全服操作与维护</h2><p>向全体入道修士发放活动福利，或执行例行商店刷新与数据清理。</p></div>
    </div>
    <div class="grid two">
      <div class="panel">
        <h3>全服发放 / 扣除资源</h3>
        <form id="bc-currency-form" class="stack">
          <div class="field"><label>灵石变动（正数发放，负数扣除）</label><input type="number" name="gold_delta" value="500" /></div>
          <div class="field"><label>修为变动（正数发放，负数扣除）</label><input type="number" name="exp_delta" value="0" /></div>
          <div><button type="submit" class="btn primary">执行全服结算</button></div>
        </form>
      </div>
      <div class="panel">
        <h3>全服发放物品或丹药</h3>
        <form id="bc-item-form" class="stack">
          <div class="field"><label>物品或丹药精确名称</label><input name="item_name" placeholder="例如：筑基丹 / 青灵草种 / 九叶仙芝" required /></div>
          <div class="field"><label>每人发放数量</label><input type="number" name="count" value="1" min="1" max="9999" required /></div>
          <div><button type="submit" class="btn primary">全服发放</button></div>
        </form>
      </div>
      <div class="panel">
        <h3>例行运维工具</h3>
        <div class="list-card">
          <div class="row">
            <div><h4>强制刷新三阁商店</h4><p>立即重新生成丹阁、器阁、百宝阁随机货架与折扣</p></div>
            <button class="btn tonal" data-action="refresh-all-shops">立即刷新</button>
          </div>
          <div class="row">
            <div><h4>清理过期请求</h4><p>清除已超过有效期的双修邀请记录</p></div>
            <button class="btn tonal" data-action="cleanup-requests">执行清理</button>
          </div>
        </div>
      </div>
    </div>`;
}

function renderBody() {
  if (state.subview?.type === 'inventory') return renderPlayerInventory();
  switch (state.tab) {
    case 'overview': return renderOverview();
    case 'players': return renderPlayers();
    case 'shop': return renderShop();
    case 'farm': return renderFarm();
    case 'adventure': return renderAdventure();
    case 'catalog': return renderCatalog();
    case 'rankings': return renderRankings();
    case 'broadcast': return renderBroadcast();
    default: return renderOverview();
  }
}

function render() {
  if (state.fatal) {
    appEl.className = 'loading-screen';
    appEl.innerHTML = `<div class="panel" style="max-width:460px;text-align:center;"><h3>无法连接管理面板</h3><p style="margin-top:8px;">${esc(state.fatal)}</p></div>`;
    return;
  }
  appEl.className = 'layout';
  appEl.innerHTML = `${renderSidebar()}<main class="content">${renderBody()}</main>`;
  enhanceSelects(appEl);
  bindPageEvents();
}

/* ==================== 事件绑定 ==================== */
function bindPageEvents() {
  appEl.querySelectorAll('[data-nav]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.subview = null;
      state.tab = btn.dataset.nav;
      refresh();
    });
  });

  appEl.querySelectorAll('[data-shop-tab]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.shopTab = btn.dataset.shopTab;
      render();
    });
  });

  appEl.querySelectorAll('[data-farm-tab]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.farmTab = btn.dataset.farmTab;
      render();
    });
  });

  appEl.querySelectorAll('[data-cat-tab]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.catalogTab = btn.dataset.catTab;
      refresh();
    });
  });

  appEl.querySelectorAll('[data-rank-kind]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.rankKind = btn.dataset.rankKind;
      refresh();
    });
  });

  appEl.querySelectorAll('[data-page]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.playersQuery.page = Number(btn.dataset.page);
      refresh();
    });
  });

  // 玩家筛选
  const pSearchBtn = document.getElementById('p-search-btn');
  if (pSearchBtn) {
    const runSearch = () => {
      state.playersQuery.search = document.getElementById('p-search').value.trim();
      state.playersQuery.cultivation_type = document.getElementById('p-type').value;
      state.playersQuery.sort_by = document.getElementById('p-sort').value;
      state.playersQuery.page = 1;
      refresh();
    };
    pSearchBtn.addEventListener('click', runSearch);
    document.getElementById('p-search').addEventListener('keydown', e => { if (e.key === 'Enter') runSearch(); });
    document.getElementById('p-type').addEventListener('change', runSearch);
    document.getElementById('p-sort').addEventListener('change', runSearch);
  }

  // 图鉴筛选
  const catSearchBtn = document.getElementById('cat-search-btn');
  if (catSearchBtn) {
    const runCat = () => {
      state.catalogSearch = document.getElementById('cat-search').value.trim();
      refresh();
    };
    catSearchBtn.addEventListener('click', runCat);
    document.getElementById('cat-search').addEventListener('keydown', e => { if (e.key === 'Enter') runCat(); });
  }

  // 全服操作表单
  const bcCurr = document.getElementById('bc-currency-form');
  if (bcCurr) {
    bcCurr.addEventListener('submit', e => {
      e.preventDefault();
      const fd = new FormData(bcCurr);
      const gold = Number(fd.get('gold_delta') || 0);
      const exp = Number(fd.get('exp_delta') || 0);
      confirmAction({
        title: '确认全服资源结算',
        message: `将为全服所有修士变动：灵石 ${gold >= 0 ? '+' : ''}${gold}，修为 ${exp >= 0 ? '+' : ''}${exp}。确认执行？`,
        onConfirm: async () => {
          const r = await post('broadcast/currency', { gold_delta: gold, exp_delta: exp });
          notify(r.message);
        },
      });
    });
  }

  const bcItem = document.getElementById('bc-item-form');
  if (bcItem) {
    bcItem.addEventListener('submit', e => {
      e.preventDefault();
      const fd = new FormData(bcItem);
      const name = String(fd.get('item_name') || '').trim();
      const count = Number(fd.get('count') || 1);
      confirmAction({
        title: '确认全服发放物品',
        message: `将为全服所有修士每人发放【${name}】x${count}。确认执行？`,
        onConfirm: async () => {
          const r = await post('broadcast/item', { item_name: name, count });
          notify(r.message);
        },
      });
    });
  }

  // 通用 data-action
  appEl.querySelectorAll('[data-action]').forEach(el => {
    el.addEventListener('click', () => handleAction(el.dataset.action, el.dataset));
  });
}

async function handleAction(action, ds) {
  try {
    if (action === 'reload') {
      await refresh();
      notify('数据已刷新');
    } else if (action === 'refresh-all-shops') {
      const r = await post('shop/refresh', { shop_id: 'all' });
      notify(r.message);
      await refresh();
    } else if (action === 'refresh-one-shop') {
      const r = await post('shop/refresh', { shop_id: ds.shop });
      notify(r.message);
      await refresh();
    } else if (action === 'cleanup-requests') {
      const r = await post('maintenance/cleanup', {});
      notify(r.message);
    } else if (action === 'back-players') {
      state.subview = null;
      state.tab = 'players';
      await refresh();
    } else if (action === 'open-inventory') {
      state.subview = { type: 'inventory', userId: ds.id };
      await refresh();
    } else if (action === 'create-player') {
      openCreatePlayerDialog();
    } else if (action === 'edit-player') {
      await openEditPlayerDialog(ds.id);
    } else if (action === 'adjust-player') {
      openAdjustPlayerDialog(ds.id, ds.name);
    } else if (action === 'delete-player') {
      confirmAction({
        title: '确认删除修士',
        message: `将永久删除【${ds.name}】(${ds.id}) 的修士档案、储物戒与随身药园数据，无法恢复！`,
        confirmLabel: '确认删除',
        onConfirm: async () => {
          const r = await post('players/delete', { user_id: ds.id });
          notify(r.message);
          await refresh();
        },
      });
    } else if (action === 'inv-add') {
      openDialog({
        title: '发放物品或丹药',
        subtitle: '丹药会自动入丹药背包，其他道具自动入储物戒',
        bodyHtml: `
          <div class="form-grid">
            <div class="field full"><label>名称（需与图鉴一致）</label><input name="item_name" required placeholder="例如：筑基丹 / 青灵草种 / 青钢剑" /></div>
            <div class="field full"><label>数量</label><input type="number" name="count" value="1" min="1" max="99999" required /></div>
          </div>`,
        submitLabel: '发放',
        onSubmit: async fd => {
          const r = await post('players/inventory/add', {
            user_id: ds.id,
            item_name: fd.get('item_name'),
            count: Number(fd.get('count')),
          });
          notify(r.message);
          await refresh();
        },
      });
    } else if (action === 'inv-remove') {
      openDialog({
        title: `移除 ${ds.name}`,
        bodyHtml: `<div class="field"><label>移除数量（当前持有 ${ds.count}）</label><input type="number" name="count" value="1" min="1" max="${ds.count}" required /></div>`,
        submitLabel: '确认移除',
        onSubmit: async fd => {
          const r = await post('players/inventory/remove', {
            user_id: ds.id,
            item_name: ds.name,
            bucket: ds.bucket,
            count: Number(fd.get('count')),
          });
          notify(r.message);
          await refresh();
        },
      });
    } else if (action === 'shop-add-item' || action === 'shop-edit-item') {
      const isEdit = action === 'shop-edit-item';
      openDialog({
        title: isEdit ? `调整商品：${ds.name}` : '临时上架商品',
        bodyHtml: `
          <div class="form-grid">
            <div class="field full"><label>商品名称</label><input name="name" value="${esc(ds.name || '')}" ${isEdit ? 'readonly' : 'required'} placeholder="输入图鉴中的丹药/兵器/物品名" /></div>
            <div class="field"><label>售价（灵石）</label><input type="number" name="price" value="${esc(ds.price || 100)}" min="1" required /></div>
            <div class="field"><label>库存</label><input type="number" name="stock" value="${esc(ds.stock || 5)}" min="0" max="9999" required /></div>
          </div>`,
        onSubmit: async fd => {
          const r = await post('shop/item/update', {
            shop_id: ds.shop,
            name: fd.get('name'),
            price: Number(fd.get('price')),
            stock: Number(fd.get('stock')),
            action: 'update',
          });
          notify(r.message);
          await refresh();
        },
      });
    } else if (action === 'shop-del-item') {
      confirmAction({
        title: '确认下架商品',
        message: `确定从当前货架移除「${ds.name}」吗？`,
        onConfirm: async () => {
          const r = await post('shop/item/update', { shop_id: ds.shop, name: ds.name, action: 'delete' });
          notify(r.message);
          await refresh();
        },
      });
    } else if (action === 'farm-detail') {
      const d = await get('farm/detail', { user_id: ds.id });
      const rows = d.plots.map(p => `
        <tr>
          <td>${p.plot_index} 号地</td>
          <td><strong>${esc(p.herb_name)}</strong></td>
          <td>${p.is_withered ? '<span class="badge off">已枯萎</span>' : (p.is_mature ? '<span class="badge good">已成熟</span>' : `剩 ${fmtDur(p.remaining_seconds)}`)}${p.pests ? ` <span class="badge bad">虫×${p.pests}</span>` : ''}</td>
          <td class="num">${p.base_yield}</td>
          <td class="num">${p.stolen_count}</td>
          <td class="num">${p.water_count}</td>
        </tr>`).join('') || '<tr><td colspan="6" class="empty">所有地块均为空闲</td></tr>';
      openDialog({
        title: `${d.user_name} 的药园地块`,
        subtitle: `已开垦 ${d.profile.unlocked_plots} 块 ｜ 灵土 Lv.${d.profile.soil_level}`,
        wide: true,
        bodyHtml: `<div class="table-wrap"><table class="table"><thead><tr><th>地块</th><th>作物</th><th>状态</th><th class="num">基础产</th><th class="num">被偷</th><th class="num">被浇水</th></tr></thead><tbody>${rows}</tbody></table></div>`,
        onSubmit: null,
      });
    } else if (action === 'farm-edit') {
      const soils = state.meta?.soil_levels || [];
      openDialog({
        title: `管理 ${ds.name} 的随身药园`,
        bodyHtml: `
          <div class="form-grid">
            <div class="field"><label>已开垦地块数（1~${state.meta?.max_plots || 9}）</label><input type="number" name="unlocked_plots" value="${ds.plots}" min="1" max="${state.meta?.max_plots || 9}" required /></div>
            <div class="field"><label>灵土品级</label>
              <select name="soil_level">
                ${soils.map(s => `<option value="${s.level}"${Number(ds.soil) === s.level ? ' selected' : ''}>Lv.${s.level} ${esc(s.name)}</option>`).join('')}
              </select>
            </div>
            <div class="field full"><label class="check"><input type="checkbox" name="mature_now" value="1" /><span>立即催熟该药园所有生长中的灵草</span></label></div>
          </div>`,
        onSubmit: async fd => {
          const r = await post('farm/update', {
            user_id: ds.id,
            unlocked_plots: Number(fd.get('unlocked_plots')),
            soil_level: Number(fd.get('soil_level')),
            mature_now: Boolean(fd.get('mature_now')),
          });
          notify(r.message);
          await refresh();
        },
      });
    } else if (action === 'adv-cancel') {
      confirmAction({
        title: '强制撤回历练',
        message: `确定强制解除【${ds.name}】的在途历练状态并恢复为空闲吗？`,
        onConfirm: async () => {
          const r = await post('adventure/cancel', { user_id: ds.id });
          notify(r.message);
          await refresh();
        },
      });
    }
  } catch (err) {
    notify(err?.message || '操作失败', 'error');
  }
}

function openCreatePlayerDialog() {
  const roots = state.meta?.spirit_roots || ['木灵根'];
  openDialog({
    title: '新建修士',
    bodyHtml: `
      <div class="form-grid">
        <div class="field"><label>用户 ID（QQ/平台 ID）</label><input name="user_id" required /></div>
        <div class="field"><label>道号</label><input name="user_name" required /></div>
        <div class="field"><label>修炼路线</label><select name="cultivation_type"><option value="灵修">灵修</option><option value="体修">体修</option></select></div>
        <div class="field"><label>灵根</label><select name="spiritual_root">${roots.map(r => `<option value="${esc(r)}">${esc(r)}</option>`).join('')}</select></div>
        <div class="field"><label>初始灵石</label><input type="number" name="gold" value="500" min="0" /></div>
        <div class="field"><label>初始修为</label><input type="number" name="experience" value="0" min="0" /></div>
      </div>`,
    submitLabel: '创建',
    onSubmit: async fd => {
      const r = await post('players/create', {
        user_id: fd.get('user_id'),
        user_name: fd.get('user_name'),
        cultivation_type: fd.get('cultivation_type'),
        spiritual_root: fd.get('spiritual_root'),
        gold: Number(fd.get('gold') || 0),
        experience: Number(fd.get('experience') || 0),
      });
      notify(r.message);
      await refresh();
    },
  });
}

async function openEditPlayerDialog(userId) {
  const d = await get('players/detail', { user_id: userId });
  const p = d.player;
  const levels = p.cultivation_type === '体修' ? (state.meta?.levels_body || []) : (state.meta?.levels_spirit || []);
  const baseRoots = state.meta?.spirit_roots || [p.spiritual_root];
  const roots = baseRoots.includes(p.spiritual_root) ? baseRoots : [p.spiritual_root, ...baseRoots];
  openDialog({
    title: `编辑修士：${p.user_name}`,
    subtitle: `ID: ${p.user_id} ｜ 战力 ${fmtNum(d.power)}`,
    wide: true,
    bodyHtml: `
      <div class="form-grid">
        <div class="field"><label>道号</label><input name="user_name" value="${esc(p.user_name)}" required /></div>
        <div class="field"><label>境界</label><select name="level_index">${levels.map(l => `<option value="${l.index}"${l.index === p.level_index ? ' selected' : ''}>${l.index}. ${esc(l.name)}</option>`).join('')}</select></div>
        <div class="field"><label>灵根</label><select name="spiritual_root">${roots.map(r => `<option value="${esc(r)}"${r === p.spiritual_root ? ' selected' : ''}>${esc(r)}</option>`).join('')}</select></div>
        <div class="field"><label>寿元</label><input type="number" name="lifespan" value="${p.lifespan}" min="0" /></div>
        <div class="field"><label>飞升转数</label><input type="number" name="ascension" value="${p.ascension || 0}" min="0" max="99" /></div>
        <div class="field"><label>修为</label><input type="number" name="experience" value="${p.experience}" min="0" /></div>
        <div class="field"><label>灵石</label><input type="number" name="gold" value="${p.gold}" min="0" /></div>
        <div class="field"><label>破境保底加成 (0~45%)</label><input type="number" name="level_up_rate" value="${p.level_up_rate}" min="0" max="45" /></div>
        <div class="field"><label class="check"><input type="checkbox" name="has_resurrection_pill" value="1"${p.has_resurrection_pill ? ' checked' : ''} /><span>拥有回生丹护魂效果</span></label></div>
        <div class="field full"><label class="check"><input type="checkbox" name="reset_state" value="1" /><span>强制重置状态为「空闲」（解除卡死闭关/历练）</span></label></div>
      </div>`,
    onSubmit: async fd => {
      const r = await post('players/update', {
        user_id: p.user_id,
        user_name: fd.get('user_name'),
        level_index: Number(fd.get('level_index')),
        spiritual_root: fd.get('spiritual_root'),
        lifespan: Number(fd.get('lifespan')),
        ascension: Number(fd.get('ascension')),
        experience: Number(fd.get('experience')),
        gold: Number(fd.get('gold')),
        level_up_rate: Number(fd.get('level_up_rate')),
        has_resurrection_pill: Boolean(fd.get('has_resurrection_pill')),
        reset_state: Boolean(fd.get('reset_state')),
      });
      notify(r.message);
      await refresh();
    },
  });
}

function openAdjustPlayerDialog(userId, name) {
  openDialog({
    title: `快捷调整资源：${name}`,
    subtitle: '正数增加，负数扣除',
    bodyHtml: `
      <div class="form-grid">
        <div class="field"><label>灵石变动</label><input type="number" name="gold_delta" value="0" /></div>
        <div class="field"><label>修为变动</label><input type="number" name="exp_delta" value="0" /></div>
      </div>`,
    submitLabel: '应用',
    onSubmit: async fd => {
      const r = await post('players/adjust', {
        user_id: userId,
        gold_delta: Number(fd.get('gold_delta') || 0),
        exp_delta: Number(fd.get('exp_delta') || 0),
      });
      notify(r.message);
      await refresh();
    },
  });
}

/* ==================== 启动入口 ==================== */
async function boot() {
  if (!bridge) {
    state.fatal = '请在 AstrBot 管理面板的插件详情页「修仙管理」中打开本页面。';
    render();
    return;
  }
  try {
    const ctx = await bridge.ready();
    const applyTheme = c => {
      document.documentElement.dataset.theme = c?.isDark ? 'dark' : 'light';
    };
    applyTheme(ctx);
    bridge.onContext?.(applyTheme);
    state.meta = await get('meta');
    await loadCurrentView();
    render();
  } catch (err) {
    state.fatal = err?.message || '初始化修仙管理面板失败。';
    render();
  }
}

boot();

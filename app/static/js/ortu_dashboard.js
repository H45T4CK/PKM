'use strict';

function filterLinimasa(mode, btnEl) {
    const validModes = ['all', 'tahsin', 'tahfidz', 'unverified'];
    const activeMode = validModes.includes(mode) ? mode : 'all';

    document.querySelectorAll('.timeline-filter-pill').forEach(btn => {
        btn.classList.remove('active');
        btn.setAttribute('aria-pressed', 'false');
    });

    const targetBtn = btnEl || document.querySelector(`.timeline-filter-pill[data-filter-mode="${activeMode}"]`);
    if (targetBtn) {
        targetBtn.classList.add('active');
        targetBtn.setAttribute('aria-pressed', 'true');
    }

    const cols = document.querySelectorAll('.timeline-col');
    const cards = document.querySelectorAll('.linimasa-card');

    cols.forEach(col => {
        const colType = col.getAttribute('data-col-type');
        const isSingleType = activeMode === 'tahsin' || activeMode === 'tahfidz';
        const isVisible = !isSingleType || colType === activeMode;

        col.style.display = isVisible ? '' : 'none';
        col.classList.toggle('col-lg-6', !isSingleType);
    });

    cards.forEach(card => {
        const paraf = card.getAttribute('data-paraf');
        const isVisible = activeMode !== 'unverified' || paraf === 'no';
        card.style.display = isVisible ? '' : 'none';
    });

    cols.forEach(col => {
        const emptyNotice = col.querySelector('.empty-filter-notice');
        if (!emptyNotice) return;

        const colCards = col.querySelectorAll('.linimasa-card');
        const hasVisibleCard = Array.from(colCards).some(c => c.style.display !== 'none');
        emptyNotice.classList.toggle('d-none', colCards.length === 0 || hasVisibleCard);
    });
}

function jumpToUnverified() {
    filterLinimasa('unverified', null);

    const section = document.getElementById('sectionLinimasa');
    if (!section) return;

    const prefersReducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    section.scrollIntoView({
        behavior: prefersReducedMotion ? 'auto' : 'smooth',
        block: 'start'
    });
}
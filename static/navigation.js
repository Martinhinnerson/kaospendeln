function applyBlockchainNavigation() {
    const enabled = localStorage.getItem('kaos_blockchain') === 'true';
    document.querySelectorAll('.bc-only').forEach(link => {
        link.hidden = !enabled;
    });
    return enabled;
}

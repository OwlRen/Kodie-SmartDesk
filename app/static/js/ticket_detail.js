(() => {
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const copyButton = document.querySelector('[data-copy-reply]');
  const copyStatus = document.querySelector('[data-copy-status]');
  const statusForm = document.querySelector('[data-status-form]');

  copyButton?.addEventListener('click', async () => {
    const reply = copyButton.dataset.reply || '';
    try {
      if (!navigator.clipboard?.writeText) throw new Error('clipboard_unavailable');
      await navigator.clipboard.writeText(reply);
      copyStatus.textContent = 'Resposta copiada para a área de transferência.';
    } catch {
      copyStatus.textContent = 'Não foi possível acessar a área de transferência neste navegador.';
    }
  });

  statusForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const message = statusForm.querySelector('[data-status-message]');
    const button = statusForm.querySelector('button[type="submit"]');
    const status = statusForm.elements.status.value;
    const description = statusForm.elements.description.value.trim();
    button.disabled = true;
    message.textContent = 'Atualizando status…';
    try {
      const response = await fetch(`/dashboard/api/tickets/${encodeURIComponent(statusForm.dataset.ticketId)}/status`, {
        method: 'PATCH',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
        body: JSON.stringify({ status, description: description || null }),
      });
      if (response.status === 401) {
        window.location.assign('/login');
        return;
      }
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        const detail = body?.error || {};
        const messages = {
          403: 'A sessão de segurança expirou. Atualize a página e tente novamente.',
          404: 'Atendimento não encontrado.',
          409: 'Esta transição de status não é permitida.',
          422: 'O status informado é inválido.',
          429: 'Muitas solicitações. Aguarde e tente novamente.',
          500: 'Falha interna ao atualizar o status.',
          503: 'O banco de dados está indisponível.',
        };
        throw new Error(messages[response.status] || detail.message || 'Não foi possível atualizar o status.');
      }
      message.textContent = 'Status atualizado. Recarregando os detalhes e o histórico…';
      window.location.reload();
    } catch (error) {
      message.textContent = error.message || 'Falha de comunicação. Tente novamente.';
      button.disabled = false;
    }
  });
})();

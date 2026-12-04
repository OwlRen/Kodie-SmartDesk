(() => {
  const form = document.querySelector('#ticket-form');
  if (!form) return;

  const button = form.querySelector('#analyze-ticket');
  const buttonLabel = button.querySelector('span');
  const status = form.querySelector('#form-status');
  const keyInput = form.elements.idempotency_key;
  const newOperationButton = form.querySelector('[data-new-operation]');
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const inputs = ['customer-name', 'customer-email', 'customer-message'].map((id) => document.getElementById(id));
  const count = document.querySelector('#message-count');
  const resultPanel = document.querySelector('[data-result]');
  const resultEmpty = document.querySelector('[data-result-empty]');
  const resultLink = document.querySelector('[data-result-link]');
  let inFlight = false;
  let lastAttempted = null;
  let created = false;

  const currentPayload = () => ({
    customer_name: inputs[0].value.trim(),
    customer_email: inputs[1].value.trim(),
    message: inputs[2].value.trim(),
  });

  const setStatus = (message, isError = false) => {
    status.textContent = message;
    status.classList.toggle('is-error', isError);
  };

  const validate = () => {
    let valid = true;
    inputs.forEach((input) => {
      const value = input.value.trim();
      const errorElement = document.querySelector(`[data-error-for="${input.id}"]`);
      let message = '';
      if (!value) message = 'Este campo é obrigatório.';
      else if (input.id === 'customer-email' && !input.validity.valid) message = 'Informe um e-mail válido.';
      else if (value.length > Number(input.maxLength)) message = `Use até ${input.maxLength} caracteres.`;
      input.setAttribute('aria-invalid', String(Boolean(message)));
      errorElement.textContent = message;
      if (message) valid = false;
    });
    return valid;
  };

  const apiRequest = async (url, options = {}) => {
    const response = await fetch(url, {
      credentials: 'same-origin',
      ...options,
      headers: {
        'X-CSRF-Token': csrf,
        ...(options.headers || {}),
      },
    });
    if (response.status === 401) {
      window.location.assign('/login');
      throw new Error('Sessão expirada. Entre novamente.');
    }
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = body?.error || {};
      const error = new Error(detail.message || 'Não foi possível concluir a operação.');
      error.status = response.status;
      error.code = detail.code || '';
      throw error;
    }
    return body;
  };

  const newOperation = async () => {
    const result = await apiRequest(form.dataset.operationEndpoint, { method: 'POST' });
    keyInput.value = result.idempotency_key;
    lastAttempted = null;
    created = false;
    resultPanel.hidden = true;
    resultEmpty.hidden = false;
    resultLink.hidden = true;
    button.disabled = false;
    buttonLabel.textContent = 'Analisar atendimento';
    newOperationButton.hidden = true;
    setStatus('Nova operação preparada.');
  };

  const displayResult = (ticket) => {
    const values = {
      id: ticket.id,
      category: ticket.category,
      priority: ticket.priority,
      department: ticket.department,
      summary: ticket.summary,
      reply: ticket.suggested_reply,
      destination: ticket.routing_destination,
    };
    Object.entries(values).forEach(([name, value]) => {
      const target = document.querySelector(`[data-result-${name}]`);
      if (target) target.textContent = String(value ?? '');
    });
    resultLink.href = `/dashboard/tickets/${encodeURIComponent(ticket.id)}`;
    resultPanel.hidden = false;
    resultEmpty.hidden = true;
    resultLink.hidden = false;
  };

  inputs[2].addEventListener('input', () => {
    count.textContent = String(inputs[2].value.length);
  });

  form.addEventListener('input', () => {
    if (created) newOperationButton.hidden = false;
  });

  newOperationButton.addEventListener('click', async () => {
    if (inFlight) return;
    inFlight = true;
    newOperationButton.disabled = true;
    try {
      await newOperation();
      created = false;
    } catch {
      setStatus('Não foi possível preparar uma nova operação. Recarregue a página e tente novamente.', true);
    } finally {
      newOperationButton.disabled = false;
      inFlight = false;
    }
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (inFlight || !validate()) {
      if (!inFlight) setStatus('Revise os campos destacados antes de continuar.', true);
      return;
    }
    if (form.dataset.webhookConfigured !== 'true') {
      setStatus('A integração com o webhook ainda não está configurada.', true);
      return;
    }

    const payload = currentPayload();
    const samePayload = lastAttempted && JSON.stringify(lastAttempted) === JSON.stringify(payload);
    inFlight = true;
    button.disabled = true;
    buttonLabel.textContent = 'Analisando…';
    if (!samePayload && lastAttempted) {
      try {
        await newOperation();
        setStatus('Os dados foram alterados. Uma nova operação foi iniciada.');
      } catch {
        setStatus('Não foi possível iniciar uma nova operação. Tente novamente.', true);
        inFlight = false;
        button.disabled = false;
        buttonLabel.textContent = 'Analisar atendimento';
        return;
      }
    }
    lastAttempted = payload;
    try {
      const result = await apiRequest(form.dataset.endpoint, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Idempotency-Key': keyInput.value,
        },
        body: JSON.stringify(payload),
      });
      displayResult(result);
      created = true;
      buttonLabel.textContent = 'Atendimento criado';
      newOperationButton.hidden = false;
      setStatus('Atendimento criado e classificado. A resposta sugerida precisa de revisão humana.');
    } catch (error) {
      if (error.status === 409 && error.code === 'idempotency_key_conflict') {
        try {
          await newOperation();
          lastAttempted = null;
          setStatus('Os dados foram alterados desde uma tentativa anterior. Uma nova operação foi preparada; confira e envie novamente.', true);
        } catch {
          setStatus(error.message, true);
        }
      } else {
        const retry = error.status === 504 || error.status === 503
          ? ' O resultado pode ser desconhecido. Tente novamente sem alterar os dados para preservar a chave de idempotência.'
          : '';
        setStatus(`${error.message}${retry}`, true);
      }
    } finally {
      inFlight = false;
      if (!created) {
        button.disabled = false;
        buttonLabel.textContent = 'Tentar novamente';
      }
    }
  });
})();

async function loadPlan() {
      const response = await fetch('/api/plans');
      if (!response.ok) return;
      const data = await response.json();
      const plan = (data.plans || [])[0] || {};
      document.getElementById('plan-name').textContent = plan.name || '';
      document.getElementById('plan-description').textContent = plan.description || '';
      if (Number(plan.price_amount) === 0) {
        document.getElementById('plan-price').textContent = 'Free';
      } else {
        document.getElementById('plan-price').textContent =
          Number(plan.price_amount).toFixed(2) + ' ' + (plan.currency || '') +
          ' / ' + (plan.billing_period || '');
      }
      document.getElementById('plan-introductory').textContent =
        plan.introductory ? 'Introductory price.' : '';
      const limits = plan.limits || {};
      const parts = [];
      if (limits.max_seats != null) parts.push(limits.max_seats + ' seats per organisation');
      if (!data.local_unlimited_operations && limits.max_operations_per_month != null) parts.push(limits.max_operations_per_month + ' operations per month');
      document.getElementById('plan-limits').textContent =
        parts.length ? 'Limits: ' + parts.join(', ') : '';
    }

    document.getElementById('lead-form').addEventListener('submit', async function (event) {
      event.preventDefault();
      const email = document.getElementById('lead-email').value;
      const message = document.getElementById('lead-message');
      message.textContent = '';
      try {
        const response = await fetch('/api/leads', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({email: email, consent_version: 'v1'})
        });
        const data = await response.json();
        if (response.ok) {
          if (data.status === 'already_on_list') {
            message.textContent = 'You are already on the list.';
          } else {
            message.textContent = 'Thanks. You are on the list.';
          }
        } else {
          message.textContent = (data.error && data.error.message) || 'Sign-up failed.';
        }
      } catch (err) {
        message.textContent = 'Sign-up failed.';
      }
    });

    loadPlan();

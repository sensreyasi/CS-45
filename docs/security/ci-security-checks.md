# CI Security Checks

The Week 6 CI pipeline includes:

- Pytest for regression testing
- Ruff for code-quality reporting
- Bandit for Python security scanning
- pip-audit for dependency vulnerability scanning
- Gitleaks for secret scanning

Current local results:

- Pytest: 129 passed, 1 non-blocking warning
- Bandit: no medium/high issues
- pip-audit: no known vulnerabilities
- Ruff: existing project-wide code-quality findings remain and are currently non-blocking

### Ruff

Ruff runs in GitHub Actions as a reporting-only code-quality check using `continue-on-error: true`.

This means Ruff findings are visible in CI but do not currently fail the workflow. The team should either resolve the remaining findings and make Ruff blocking before final release, or explicitly retain it as reporting-only for the MVP.

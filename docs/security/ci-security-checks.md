# CI Security Checks

The Week 6 CI pipeline includes:

- Pytest for regression testing
- Ruff for code-quality reporting
- Bandit for Python security scanning
- pip-audit for dependency vulnerability scanning
- Gitleaks for secret scanning

Current local results:

- Pytest: 63 passed
- Bandit: no medium/high issues
- pip-audit: no known vulnerabilities
- Ruff: existing project-wide code-quality findings remain and are currently non-blocking

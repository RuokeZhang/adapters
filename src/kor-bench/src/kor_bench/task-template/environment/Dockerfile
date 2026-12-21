FROM python:3.13-slim-bookworm

# The verifier runs upstream's answer matching, which parses LaTeX with sympy.
RUN pip install --no-cache-dir sympy==1.13.3 antlr4-python3-runtime==4.11.0

WORKDIR /workspace

RUN mkdir -p /logs/verifier

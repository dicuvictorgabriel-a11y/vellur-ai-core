FROM vellur-ai-core/agent:local
USER root
COPY agent/convergence_executor.py /opt/convergence_executor.py
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 CMD ["python3", "/opt/convergence_executor.py", "--health"]
ENTRYPOINT ["python3", "/opt/convergence_executor.py"]

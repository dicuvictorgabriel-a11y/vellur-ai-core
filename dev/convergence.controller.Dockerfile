FROM vellur-ai-core/autopilot:local
USER root
COPY autopilot/app /app/app
RUN chmod -R a+rX /app/app
USER 10001
CMD ["python", "-m", "app.convergence_main"]

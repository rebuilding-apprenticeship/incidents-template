// Plain log lines on stderr: "<time> <LEVEL> <name> <message>".

export function logger(name: string) {
  const line = (level: string, message: string) =>
    process.stderr.write(`${new Date().toISOString()} ${level} ${name} ${message}\n`);
  return {
    // Debug lines only show with TALLY_LOG_LEVEL=DEBUG.
    debug: (m: string) => process.env.TALLY_LOG_LEVEL === "DEBUG" && line("DEBUG", m),
    info: (m: string) => line("INFO", m),
    warning: (m: string) => line("WARNING", m),
    error: (m: string) => line("ERROR", m),
  };
}

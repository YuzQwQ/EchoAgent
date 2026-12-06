## ADDED Requirements

### Requirement: Browser startup points to compiled renderer artifacts
The backend root SHALL redirect to the compiled renderer entry under /ui/renderer/index.html. Static paths SHALL resolve from the project directory rather than cwd. Documentation SHALL require renderer build before browser use and identify Electron and optional legacy Streamlit commands accurately.

#### Scenario: Browser opens the documented entry
- **WHEN** the renderer has been built and a user opens the backend root
- **THEN** the redirect serves compiled JavaScript, styles and required local assets without referring to raw TypeScript

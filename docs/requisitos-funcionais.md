# Requisitos Funcionais — Plataforma de Curtas-Metragens

## Módulo 1 — Autenticação e Gestão de Utilizadores

| Código | Descrição |
|--------|-----------|
| RF01 | O sistema deve permitir que o utilizador crie uma conta fornecendo nome, e-mail e palavra-passe. |
| RF02 | O sistema deve permitir que o utilizador efetue login utilizando as suas credenciais. |
| RF03 | O sistema deve permitir que o utilizador termine a sua sessão através da funcionalidade de logout. |
| RF04 | O sistema deve permitir que o utilizador recupere a palavra-passe através do e-mail registado. |
| RF05 | O sistema deve permitir que o utilizador visualize as informações do seu perfil. |
| RF06 | O sistema deve permitir que o utilizador edite os seus dados de perfil (nome e palavra-passe). |
| RF07 | O sistema deve permitir que o utilizador visualize o histórico dos conteúdos assistidos. |

## Módulo 2 — Gestão de Curtas-Metragens

| Código | Descrição |
|--------|-----------|
| RF08 | O sistema deve permitir que o utilizador realize o upload de curtas-metragens. |
| RF09 | O sistema deve permitir que o utilizador associe uma capa à curta-metragem. |
| RF10 | O sistema deve permitir que o utilizador forneça título, descrição, categoria e etiquetas para cada curta-metragem. |
| RF11 | O sistema deve permitir que o utilizador visualize todas as curtas-metragens disponíveis. |
| RF12 | O sistema deve permitir que o utilizador visualize os detalhes de uma curta-metragem. |
| RF13 | O sistema deve permitir que o autor edite as informações de uma curta-metragem publicada. |
| RF14 | O sistema deve permitir que o autor elimine uma curta-metragem publicada. |
| RF15 | O sistema deve permitir que o utilizador adicione conteúdos aos favoritos. |
| RF16 | O sistema deve permitir que o utilizador remova conteúdos dos favoritos. |

## Módulo 3 — Compressão Multimédia

| Código | Descrição |
|--------|-----------|
| RF17 | O sistema deve comprimir automaticamente vídeos enviados pelos utilizadores. |
| RF18 | O sistema deve comprimir automaticamente imagens de capa e miniaturas. |
| RF19 | O sistema deve armazenar informações sobre o tamanho original e o tamanho comprimido dos ficheiros. |
| RF20 | O sistema deve calcular e apresentar a taxa de compressão dos conteúdos multimédia. |
| RF21 | O sistema deve registar o tempo de processamento necessário para a compressão dos ficheiros. |
| RF22 | O sistema deve permitir a descompressão dos conteúdos quando necessário para reprodução. |

## Módulo 4 — Streaming e Reprodução

| Código | Descrição |
|--------|-----------|
| RF23 | O sistema deve permitir a reprodução de curtas-metragens através de streaming sob demanda (VOD). |
| RF24 | O sistema deve permitir a reprodução de transmissões em tempo real. |
| RF25 | O sistema deve disponibilizar os controlos Play, Pause e Stop. |
| RF26 | O sistema deve permitir avançar e retroceder o conteúdo reproduzido. |
| RF27 | O sistema deve permitir o controlo do volume durante a reprodução. |
| RF28 | O sistema deve apresentar o progresso da reprodução ao utilizador. |
| RF29 | O sistema deve adaptar a transmissão para reprodução contínua dos conteúdos. |
| RF30 | O sistema deve permitir a reprodução offline de conteúdos previamente descarregados. |

## Módulo 5 — Pesquisa e Descoberta

| Código | Descrição |
|--------|-----------|
| RF31 | O sistema deve permitir pesquisar curtas-metragens pelo título. |
| RF32 | O sistema deve permitir pesquisar curtas-metragens por categoria. |
| RF33 | O sistema deve permitir pesquisar curtas-metragens por etiquetas. |
| RF34 | O sistema deve permitir filtrar conteúdos por data de publicação. |
| RF35 | O sistema deve permitir ordenar conteúdos por popularidade. |
| RF36 | O sistema deve permitir ordenar conteúdos pelos mais recentes. |

## Módulo 6 — Download e Conteúdo Offline

| Código | Descrição |
|--------|-----------|
| RF37 | O sistema deve permitir o download de conteúdos autorizados. |
| RF38 | O sistema deve permitir ao utilizador visualizar os conteúdos descarregados. |
| RF39 | O sistema deve permitir a remoção de conteúdos armazenados localmente. |

## Módulo 7 — Avaliação e Interação

| Código | Descrição |
|--------|-----------|
| RF40 | O sistema deve permitir que o utilizador atribua um gosto a uma curta-metragem. |
| RF41 | O sistema deve permitir que o utilizador atribua um não gosto a uma curta-metragem. |
| RF42 | O sistema deve impedir que um utilizador atribua simultaneamente gosto e não gosto ao mesmo conteúdo. |
| RF43 | O sistema deve permitir que o utilizador altere a sua avaliação. |
| RF44 | O sistema deve apresentar o número total de gostos de cada curta-metragem. |
| RF45 | O sistema deve apresentar o número total de não gostos de cada curta-metragem. |
| RF46 | O sistema deve permitir que o utilizador comente uma curta-metragem. |
| RF47 | O sistema deve permitir que o utilizador visualize comentários publicados. |
| RF48 | O sistema deve permitir que o utilizador elimine comentários da sua autoria. |

## Módulo 8 — Administração

| Código | Descrição |
|--------|-----------|
| RF49 | O sistema deve permitir que o administrador visualize todos os utilizadores registados. |
| RF50 | O sistema deve permitir que o administrador bloqueie e desbloqueie utilizadores. |
| RF51 | O sistema deve permitir que o administrador remova conteúdos inadequados. |
| RF52 | O sistema deve permitir que o administrador visualize todos os conteúdos publicados. |
| RF53 | O sistema deve permitir que o administrador gerencie permissões e papéis dos utilizadores. |
| RF54 | O sistema deve permitir que o administrador visualize os logs de atividade do sistema. |
| RF55 | O sistema deve permitir que o administrador filtre logs por utilizador, data e tipo de evento. |
| RF56 | O sistema deve permitir que o administrador visualize estatísticas gerais através de um dashboard. |
| RF57 | O sistema deve apresentar estatísticas de utilizadores registados. |
| RF58 | O sistema deve apresentar estatísticas de uploads realizados. |
| RF59 | O sistema deve apresentar estatísticas de visualizações dos conteúdos. |
| RF60 | O sistema deve apresentar estatísticas de downloads realizados. |
| RF61 | O sistema deve apresentar estatísticas de gostos e não gostos. |

## Módulo 9 — Segurança

| Código | Descrição |
|--------|-----------|
| RF62 | O sistema deve autenticar utilizadores através de tokens de acesso. |
| RF63 | O sistema deve restringir o acesso a funcionalidades de acordo com o perfil do utilizador. |
| RF64 | O sistema deve registar tentativas de acesso ao sistema. |
| RF65 | O sistema deve proteger os dados transmitidos entre cliente e servidor. |
| RF66 | O sistema deve validar os ficheiros enviados antes do armazenamento. |
| RF67 | O sistema deve registar eventos críticos para auditoria. |

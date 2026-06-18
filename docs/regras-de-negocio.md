# Regras de Negócio — Plataforma de Curtas-Metragens

| Código | Regra | Impacto no Frontend |
|--------|-------|---------------------|
| RN01 | Cada endereço de e-mail só pode estar associado a uma única conta de utilizador. | Validação em tempo real no formulário de registo; mostrar erro descritivo se e-mail já existe. |
| RN02 | Apenas utilizadores autenticados podem realizar uploads, comentários, avaliações, downloads e gestão de favoritos. | Redirecionar para login ao acionar estas ações sem sessão ativa. |
| RN03 | Apenas o autor da curta-metragem pode editar ou eliminar o conteúdo publicado. | Exibir botões de edição/eliminação somente para o autor autenticado. |
| RN04 | Uma curta-metragem só pode ser publicada se possuir vídeo, título, descrição e categoria. | Formulário de upload com validação de campos obrigatórios; botão "Publicar" desativado até todos os campos estarem preenchidos. |
| RN05 | O sistema deve aceitar apenas formatos multimédia definidos pela administração. | Validação de tipo de ficheiro no seletor de ficheiros (accept attribute); mensagem de erro clara para formatos não suportados. |
| RN06 | Todo conteúdo multimédia enviado deve ser comprimido antes do armazenamento definitivo. | Exibir progresso de processamento/compressão após upload; não exibir o conteúdo como disponível antes da conclusão. |
| RN07 | Cada utilizador pode atribuir apenas uma avaliação por curta-metragem. | Botões de gosto/não gosto com estado toggleado; substituir avaliação anterior ao clicar na opção contrária. |
| RN08 | Um utilizador não pode atribuir simultaneamente gosto e não gosto ao mesmo conteúdo. | Desativar o botão oposto quando um já está selecionado; feedback visual imediato. |
| RN09 | O utilizador pode alterar a sua avaliação a qualquer momento. | Permitir clicar novamente para trocar avaliação ou remover. |
| RN10 | Apenas utilizadores autenticados podem publicar comentários. | Substituir caixa de comentário por CTA de login para utilizadores não autenticados. |
| RN11 | Um utilizador apenas pode eliminar comentários da sua autoria, exceto administradores. | Mostrar botão de eliminação apenas no próprio comentário; administrador vê o botão em todos. |
| RN12 | Um conteúdo não pode ser adicionado mais de uma vez à lista de favoritos do mesmo utilizador. | Ícone de favorito com estado ativo/inativo; impedir duplo clique com debounce e atualização otimista. |
| RN13 | Apenas conteúdos autorizados para download podem ser descarregados. | Exibir o botão de download somente quando o conteúdo permite; informar o utilizador quando não disponível. |
| RN14 | Utilizadores bloqueados não podem autenticar-se nem utilizar funcionalidades do sistema. | Exibir mensagem de conta bloqueada no login; invalidar sessão local se bloqueio ocorrer durante sessão ativa. |
| RN15 | O administrador pode remover qualquer conteúdo considerado inadequado. | Painel admin com ação de remoção disponível em todos os conteúdos. |
| RN16 | As permissões do sistema devem ser definidas de acordo com o papel do utilizador. | Navegação e ações condicionadas ao papel (utilizador vs. administrador). |
| RN17 | Toda ação crítica deve ser registada nos logs do sistema. | O frontend envia metadados relevantes (IP é capturado no backend) junto a ações críticas. |
| RN18 | As estatísticas do dashboard devem refletir os dados reais armazenados no sistema. | Dashboard admin sem cache longo; polling ou refresh manual para dados em tempo real. |
| RN19 | A reprodução offline só pode ocorrer para conteúdos previamente descarregados. | Player offline lê somente da lista de downloads locais; sem fallback para stream. |
| RN20 | Ficheiros corrompidos ou incompatíveis não podem ser armazenados nem reproduzidos. | Tratar erros de carregamento do player; informar utilizador e sugerir novo upload. |
| RN21 | A qualidade do streaming deve adaptar-se automaticamente à largura de banda disponível. | Player com suporte a HLS/DASH adaptativo; indicador de qualidade visível e seleção manual opcional. |
| RN22 | Ao eliminar uma curta-metragem, o sistema deve atualizar favoritos, avaliações e estatísticas associadas. | Remover imediatamente da lista de favoritos e histórico no estado local após exclusão confirmada. |
| RN23 | A recuperação da palavra-passe deve ser realizada apenas através do e-mail associado à conta. | Formulário de recuperação solicita somente e-mail; não confirmar nem negar existência do e-mail (segurança). |
| RN24 | Uma visualização só deve ser contabilizada após o utilizador assistir a uma percentagem mínima do vídeo. | Player reporta progresso de reprodução ao backend em intervalos regulares. |
| RN25 | Os logs do sistema devem permanecer armazenados pelo período definido pela administração. | Paginação e filtros na tela de logs; não limpar logs no frontend. |

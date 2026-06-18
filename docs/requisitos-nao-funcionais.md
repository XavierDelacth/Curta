# Requisitos Não Funcionais — Plataforma de Curtas-Metragens

| Código | Categoria | Requisito |
|--------|-----------|-----------|
| RNF01 | Desempenho | O sistema deve responder às solicitações dos utilizadores em até 3 segundos para operações comuns. |
| RNF02 | Disponibilidade | O sistema deve estar disponível 99% do tempo, exceto durante períodos programados de manutenção. |
| RNF03 | Escalabilidade | O sistema deve suportar o aumento do número de utilizadores e conteúdos sem degradação significativa do desempenho. |
| RNF04 | Compressão | O sistema deve reduzir o tamanho dos ficheiros multimédia mantendo uma qualidade visual aceitável para reprodução. |
| RNF05 | Streaming | O sistema deve garantir reprodução contínua dos conteúdos com interrupções mínimas em condições normais de rede. |
| RNF06 | Segurança | O sistema deve armazenar as palavras-passe utilizando algoritmos de hash seguros. |
| RNF07 | Segurança | O sistema deve utilizar HTTPS/TLS para proteger a comunicação entre cliente e servidor. |
| RNF08 | Controlo de Acesso | O sistema deve garantir que apenas utilizadores autorizados acedam às funcionalidades correspondentes ao seu perfil. |
| RNF09 | Integridade | O sistema deve garantir a integridade dos dados armazenados. |
| RNF10 | Auditoria | O sistema deve manter registos de eventos críticos para auditoria e monitorização. |
| RNF11 | Usabilidade | O sistema deve possuir uma interface intuitiva e de fácil utilização. |
| RNF12 | Compatibilidade | O sistema deve ser compatível com os navegadores Chrome, Firefox, Edge e Safari. |
| RNF13 | Portabilidade | O sistema deve funcionar corretamente nas plataformas suportadas pelo projeto. |
| RNF14 | Recuperação | O sistema deve recuperar automaticamente serviços críticos após falhas inesperadas. |
| RNF15 | Backup | O sistema deve realizar cópias de segurança periódicas dos dados armazenados. |
| RNF16 | Manutenibilidade | O código-fonte deve seguir padrões que facilitem a manutenção e evolução do sistema. |
| RNF17 | Portabilidade | O sistema deve poder ser implantado em diferentes ambientes sem alterações significativas. |
| RNF18 | Consistência | O sistema deve garantir a consistência dos dados mesmo em caso de falhas durante uploads ou processamento. |
| RNF19 | Monitorização | O sistema deve disponibilizar mecanismos de monitorização do desempenho e utilização dos recursos. |
| RNF20 | Armazenamento | O sistema deve otimizar o espaço de armazenamento através da compressão dos conteúdos multimédia. |

## Implicações para o Frontend

| RNF | Impacto no Frontend |
|-----|---------------------|
| RNF01 | Loading states, skeleton screens e feedback visual para operações lentas |
| RNF03 | Paginação e carregamento lazy dos conteúdos |
| RNF05 | Player com buffer adaptativo e indicador de qualidade de rede |
| RNF08 | Rotas protegidas por papel do utilizador; ocultar/desabilitar elementos não autorizados |
| RNF11 | Aderência às heurísticas de Nielsen; testes de usabilidade por tela |
| RNF12 | Testes cross-browser; evitar APIs não suportadas |
| RNF13 | Build nativo e web com Expo; responsive design |

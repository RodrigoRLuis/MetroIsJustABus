# Tech Stack & Architecture

## Apps & Services

### Frontend (Web Application)
* **Framework:** React
* **Language:** TypeScript
* **Why:** Garante tipagem estática e segurança no desenvolvimento da interface (tanto para Passageiros como para o Staff Operacional). Facilita a manutenção e a escalabilidade do lado do cliente.

### Core Backend (Container 1)
* **Framework:** FastAPI (Python)
* **Responsibilities:** Gestão central da infraestrutura (Network, Schedules, Trips, Tickets, Validations, Occupancy, Accounts e Disruptions).
* **Communication:** Disponibiliza uma REST API para o Frontend e para o serviço de notificações.
* **Why:** FastAPI é extremamente rápido, suporta validação de dados automática (via Pydantic) e lida muito bem com concorrência, o que é ideal para o core da aplicação.

### Notification Service (Container 2)
* **Framework:** FastAPI + Python Worker
* **Responsibilities:** Processamento assíncrono e envio de notificações para os utilizadores.
* **Communication:** Consome eventos do RabbitMQ, expõe uma REST API para o Frontend (histórico/estado das notificações) e consome a REST API do Core para procurar subscritores.
* **Why:** Separar as notificações do Core evita que picos de envio de mensagens afetem o desempenho crítico do sistema de transportes.

---

## Data & Messaging

### Database
* **Engine:** PostgreSQL
* **Structure:** Duas bases de dados lógicas/físicas:
  * **Core Database:** Armazena toda a lógica de negócio principal (bilhetes, viagens, validações).
  * **Notification Database:** Armazena o estado, histórico e templates das notificações.
* **Why:** O PostgreSQL oferece integridade referencial forte, ideal para dados críticos como transações de bilhetes e horários. A separação em duas bases de dados garante que o serviço de notificações é independente do Core.

### Message Broker
* **Engine:** RabbitMQ
* **Why:** Permite uma arquitetura *Event-Driven* entre o Core e o Notification Service. O Core apenas publica eventos (ex: "Atraso na linha X") e continua o seu trabalho, enquanto o RabbitMQ garante que o serviço de notificações recebe a mensagem e a processa ao seu próprio ritmo.

---

## Architectural Decisions

### Event-Driven Communication
O uso do RabbitMQ para publicar eventos a partir do Core para o Notification Service desacopla os sistemas. Se o serviço de notificações for abaixo, o Core continua a vender bilhetes e a validar viagens. As mensagens ficam na fila e são processadas quando o serviço de notificações recuperar.

### Containerization
O sistema está dividido em múltiplos contentores (Core num, Notifications noutro). Isto permite escalar os serviços de forma independente. Se houver um pico de notificações, podemos escalar apenas o contentor do Notification Service sem gastar recursos a escalar o Core.

### Separation of Concerns (Databases)
Ao ter uma `Core Database` e uma `Notification Database`, garantimos que *queries* pesadas para relatórios de notificações não afetam a performance da compra de bilhetes ou validação de viagens em tempo real.
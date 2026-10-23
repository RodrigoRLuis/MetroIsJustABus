# Tech Stack & Architecture

## Apps & Services

### Frontend (Web Application)
* **Framework:** React
* **Language:** TypeScript
* **Why:** Ensures static typing and safety in UI development (for both Passengers and Operational Staff). It facilitates client-side maintenance and scalability.

### Core Backend (Container 1)
* **Framework:** Flask (Python)
* **Responsibilities:** Central infrastructure management (Network, Schedules, Trips, Tickets, Validations, Occupancy, Accounts, and Disruptions).
* **Communication:** Provides a REST API for the Frontend and the Notification Service.
* **Why:** It is the framework the team is most familiar with, ensuring faster development, and it is fully capable of handling database transactions and all required core operations effectively.

### Notification Service (Container 2)
* **Framework:** Flask + Python Worker
* **Responsibilities:** Asynchronous processing and sending of notifications to users.
* **Communication:** Consumes events from RabbitMQ, exposes a REST API for the Frontend (notification history/status), and consumes the Core's REST API to lookup subscribers.
* **Why:** Decoupling notifications from the Core ensures that messaging spikes do not affect the critical performance of the transport system.

---

## Data & Messaging

### Database
* **Engine:** PostgreSQL
* **Structure:** Two logical/physical databases:
  * **Core Database:** Stores all main business logic (tickets, trips, validations).
  * **Notification Database:** Stores notification status, history, and templates.
* **Why:** PostgreSQL offers strong referential integrity, ideal for critical data like ticket transactions and schedules. Separating them into two databases ensures the notification service operates independently from the Core.

### Message Broker
* **Engine:** RabbitMQ
* **Why:** Enables an *Event-Driven* architecture between the Core and the Notification Service. The Core simply publishes events (e.g., "Delay on line X") and continues its work, while RabbitMQ ensures the notification service receives the message and processes it at its own pace.

---

## Architectural Decisions

### Event-Driven Communication
Using RabbitMQ to publish events from the Core to the Notification Service decouples the systems. If the notification service goes down, the Core continues selling tickets and validating trips. Messages remain in the queue and are processed once the notification service recovers.

### Containerization
The system is divided into multiple containers (Core in one, Notifications in another). This allows the services to scale independently. If there is a spike in notifications, we can scale just the Notification Service container without wasting resources scaling the Core.

### Separation of Concerns (Databases)
By having a `Core Database` and a `Notification Database`, we ensure that heavy queries for notification reports do not impact the real-time performance of ticket purchases or trip validations.
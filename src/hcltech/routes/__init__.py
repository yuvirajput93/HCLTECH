from hcltech.routes import search, system, tickets

routers = [tickets.router, search.router, system.router]

__all__ = ["routers"]

This is a new Django application named RoofStock. RoofStock is an inventory management system for a roofing company. The app is intended to keep track of current inventory, and automatically update inventory counts whenever material is either sent to jobsites or returned to the shop.

The application has the following business requirements:

1) This is an internal company system. Log in is required to access any features
2) All users can view the overall inventory list. This list should support search, sort, filter, and pagination
3) Only managers can add/edit/delete products from the inventory list. A product should have the following fields: Name, Color, Price, and Quantity
4) Some products, but not all, are kept in stock in multiple colors – the app must have a clear way to display when a product has multiple color options and differentiate between the colors
5) When viewing products anywhere in the application, Price should only be visible to managers. Warehouse staff and subcontract crew leaders do not need access to material pricing information
6) All users can create jobs. A job refers to a project that the company is working on. A job should have the following fields: Job Name and Customer Name. The job name must be unique in order to maintain accurate job costing
7) All users can create material orders. A material order is a list of products that is sent out to a job. Each material order must only link to a single job in order to maintain accurate job costing. A job may have multiple material orders tied to it
8) Material orders must be able to handle positive and negative quantities on products. A negative quantity is used to represent a return
9) Creating a material order should automatically update the overall inventory list without any other user input
10) Managers need a way to record new inventory received from our supplier. This needs to be distinct from the material order system, since inventory shipments do not tie to jobs in any way
11) Management would like an Analytics page, which displays useful product usage information
12) Management would like to build a mobile app sometime in the future, so the app needs to provide an API for a future mobile app to utilize

The application should also have a `seed` command that creates a demo world with a realistic product list, a `manager` user, and a `user` user for demonstration purposes.

The application uses the following tech stack:

- uv
- Django
- Django REST Framework (DRF)
- Python
- SQLite
- Tailwind with DaisyUI (Business theme)
- HTMX
- Ruff
- Pytest with factory-boy
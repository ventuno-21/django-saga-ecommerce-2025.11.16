import json

from django.conf import settings
from django.redis import get_redis_connection
from rest_framework.response import Response
from rest_framework.views import APIView

redis_conn = get_redis_connection("default")


class CartView(APIView):
    """
    API view for managing a user's shopping cart stored in Redis.
    Supports retrieving, adding, and removing items from the cart.
    """

    def get_cart_key(self, user_id: str) -> str:
        """
        Generate the Redis key used to store a user's cart.

        Args:
            user_id (str): ID of the user.

        Returns:
            str: Redis key for the user's cart.
        """
        return f"cart:user:{user_id}"

    # ----------------------------------------
    # GET — Retrieve cart
    # ----------------------------------------
    def get(self, request):
        """
        Retrieve the user’s shopping cart from Redis.

        Query Params:
            - user_id (str): The ID of the user.

        Returns:
            Response: JSON response containing the cart data.
        """
        user_id = request.query_params.get("user_id")
        if not user_id:
            return Response({"error": "user_id is required"}, status=400)

        key = self.get_cart_key(user_id)
        raw = redis_conn.get(key)

        cart = json.loads(raw) if raw else {"items": []}
        return Response(cart)

    # ----------------------------------------
    # POST — Add item to cart
    # ----------------------------------------
    def post(self, request):
        """
        Add a product to the user's shopping cart.
        If the product already exists in the cart, its quantity is increased.

        Body Params:
            - user_id (str): ID of the user.
            - product_id (int): ID of the product.
            - quantity (int): Quantity to add (default=1).
            - price (float): Product price.

        Returns:
            Response: Updated cart JSON.
        """
        user_id = request.data.get("user_id")
        product_id = request.data.get("product_id")
        quantity = int(request.data.get("quantity", 1))
        price = float(request.data.get("price", 0))

        if not all([user_id, product_id, price]):
            return Response({"error": "Missing required fields"}, status=400)

        key = self.get_cart_key(user_id)  # cart:user:1
        raw = redis_conn.get(key)
        cart = json.loads(raw) if raw else {"items": []}

        # Update quantity if product already exists
        for item in cart["items"]:
            if item["product_id"] == product_id:
                item["quantity"] += quantity
                break
        else:
            # Add new item
            cart["items"].append(
                {"product_id": product_id, "quantity": quantity, "price": price}
            )

        redis_conn.setex(key, settings.CART_EXPIRE, json.dumps(cart))
        return Response(cart, status=201)

    # ----------------------------
    # PUT — Update item in cart
    # ----------------------------
    def put(self, request):
        """
        Update the quantity or price of a product in the cart.
        If the quantity is set to 0 or less, the item is removed.
        """
        user_id = request.data.get("user_id")
        product_id = request.data.get("product_id")
        quantity = request.data.get("quantity")
        price = request.data.get("price")

        if not all([user_id, product_id]):
            return Response(
                {"error": "user_id and product_id are required"}, status=400
            )

        key = self.get_cart_key(user_id)
        raw = redis_conn.get(key)
        if not raw:
            return Response({"error": "Cart is empty"}, status=404)

        cart = json.loads(raw)
        updated = False

        for item in cart["items"]:
            if item["product_id"] == int(product_id):
                if quantity is not None:
                    item["quantity"] = int(quantity)
                    if item["quantity"] <= 0:
                        # Remove the item if quantity is 0 or less
                        cart["items"].remove(item)
                        (
                            redis_conn.setex(
                                key, settings.CART_EXPIRE, json.dumps(cart)
                            )
                            if cart["items"]
                            else redis_conn.delete(key)
                        )
                        return Response(cart)
                if price is not None:
                    item["price"] = float(price)
                updated = True
                break

        if not updated:
            return Response({"error": "Product not found in cart"}, status=404)

        redis_conn.setex(key, settings.CART_EXPIRE, json.dumps(cart))
        return Response(cart)

    # ----------------------------------------
    # DELETE — Remove item from cart
    # ----------------------------------------
    def delete(self, request):
        """
        Remove a product from the user's shopping cart.
        If the cart becomes empty, the Redis key is deleted.

        Query Params:
            - user_id (str): ID of the user.
            - product_id (int): ID of the product to remove.

        Returns:
            Response: Updated cart JSON.
        """
        user_id = request.query_params.get("user_id")
        product_id = request.query_params.get("product_id")

        if not user_id:
            return Response({"error": "user_id is required"}, status=400)

        key = self.get_cart_key(user_id)
        raw = redis_conn.get(key)
        if not raw:
            return Response({"message": "Cart is empty"})

        cart = json.loads(raw)

        cart["items"] = [
            item for item in cart["items"] if item["product_id"] != int(product_id)
        ]

        if cart["items"]:
            redis_conn.setex(key, settings.CART_EXPIRE, json.dumps(cart))
        else:
            redis_conn.delete(key)

        return Response(cart)
